"""R1: find the maker's official guide for each spike task with a free-tier search.

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/search.py gemini [model]
    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/search.py groq [model]

- gemini: Gemini with the Google Search tool (grounding). Sources come from `grounding_metadata`; their URIs are
  redirect links, resolved here with one GET each (no LLM call).
- groq: a Groq `gpt-oss` model with its built-in `browser_search` tool (the free key has no `compound`
  models). Sources come from `executed_tools`. One search request is ~9.5k tokens, over the free tier's 8,000
  tokens a minute, so the tasks run 65 s apart.

Writes results/search-<provider>.json: per task the sources in order, whether the first is official, latency,
tokens and any error.
"""

import sys
import time
from typing import Any

import httpx
from common import TASKS, env, is_official, save

PROMPT = (
    "Find the device or software maker's own official help page that explains, step by step, how to do this "
    "task. Prefer the maker's support site over forums, blogs and videos.\n\n"
    "Task: {task}\nDevice: {device}\n\n"
    "Reply with the URL of the best official page, its title, and one line on which model and software "
    "version it covers."
)


LEAN = (
    "Search the web once for the device or software maker's own official help page that explains, step by "
    "step, how to do this task. Do not open any page; judge from the search results. Prefer the maker's "
    "support site over forums, blogs and videos.\n\n"
    "Task: {task}\nDevice: {device}\n\n"
    "Reply with only the URL of the best official result."
)


def resolve(client: httpx.Client, url: str) -> str:
    """Grounding URIs are vertexaisearch redirects: follow them to the real page."""
    try:
        r = client.get(url, follow_redirects=False, timeout=15)
        return r.headers.get("location") or url
    except httpx.HTTPError:
        return url


def gemini(model: str) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=env("GEMINI_API_KEY"))
    out: dict[str, Any] = {}
    with httpx.Client() as http:
        for key, t in TASKS.items():
            t0 = time.perf_counter()
            try:
                r = client.models.generate_content(
                    model=model,
                    contents=PROMPT.format(**t),
                    config=types.GenerateContentConfig(
                        tools=[types.Tool(google_search=types.GoogleSearch())],
                        temperature=0,
                    ),
                )
            except Exception as e:  # noqa: BLE001 - the spike records every failure
                out[key] = {
                    "error": f"{type(e).__name__}: {str(e)[:300]}",
                    "seconds": _s(t0),
                }
                print(key, "ERROR", out[key]["error"][:120])
                continue
            meta = r.candidates[0].grounding_metadata if r.candidates else None
            chunks = (meta.grounding_chunks or []) if meta else []
            sources = [
                {"title": c.web.title, "url": resolve(http, c.web.uri)}
                for c in chunks
                if c.web and c.web.uri
            ]
            usage = r.usage_metadata
            out[key] = {
                "seconds": _s(t0),
                "queries": list(meta.web_search_queries or []) if meta else [],
                "sources": sources,
                "first_official": bool(sources)
                and is_official(sources[0]["url"], t["official"]),
                "any_official": any(
                    is_official(s["url"], t["official"]) for s in sources
                ),
                "answer": (r.text or "")[:1500],
                "tokens_in": usage.prompt_token_count if usage else None,
                "tokens_out": usage.candidates_token_count if usage else None,
            }
            print(key, out[key]["seconds"], "s", [s["url"] for s in sources][:5])
    return {"provider": "gemini", "model": model, "tasks": out}


def groq(model: str, prompt: str = PROMPT) -> dict[str, Any]:
    key_ = env("GROQ_API_KEY")
    out: dict[str, Any] = {}
    with httpx.Client() as http:
        for key, t in TASKS.items():
            t0 = time.perf_counter()
            r = http.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key_}"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt.format(**t)}],
                    "tools": [{"type": "browser_search"}],
                    "tool_choice": "required",
                },
                timeout=120,
            )
            if r.status_code != 200:
                out[key] = {
                    "error": f"{r.status_code}: {r.text[:300]}",
                    "seconds": _s(t0),
                }
                print(key, "ERROR", out[key]["error"][:160])
                continue
            data = r.json()
            message = data["choices"][0]["message"]
            sources: list[dict[str, str]] = []
            for tool in message.get("executed_tools") or []:
                for res in (tool.get("search_results") or {}).get("results") or []:
                    sources.append(
                        {"title": res.get("title", ""), "url": res.get("url", "")}
                    )
                if not (tool.get("search_results") or {}).get("results"):
                    sources.extend(_urls(str(tool.get("output") or "")))
            usage = data.get("usage") or {}
            out[key] = {
                "seconds": _s(t0),
                "queries": [
                    tool.get("arguments")
                    for tool in message.get("executed_tools") or []
                ],
                "sources": sources,
                "first_official": bool(sources)
                and is_official(sources[0]["url"], t["official"]),
                "any_official": any(
                    is_official(s["url"], t["official"]) for s in sources
                ),
                "answer": (message.get("content") or "")[:1500],
                "tokens_in": usage.get("prompt_tokens"),
                "tokens_out": usage.get("completion_tokens"),
            }
            print(key, out[key]["seconds"], "s", [s["url"] for s in sources][:5])
            time.sleep(65)  # one search is more than a minute's tokens on the free tier
    return {"provider": "groq", "model": model, "tasks": out}


def _urls(text: str) -> list[dict[str, str]]:
    """Sources from a browser_search output that is text: every http(s) URL, in order, once."""
    import re

    seen: list[str] = []
    for url in re.findall(r"https?://[^\s\)\]\"'<>]+", text):
        url = url.rstrip(".,;")
        if url not in seen:
            seen.append(url)
    return [{"title": "", "url": u} for u in seen]


def _s(t0: float) -> float:
    return round(time.perf_counter() - t0, 1)


if __name__ == "__main__":
    which = sys.argv[1]
    if which == "gemini":
        model = sys.argv[2] if len(sys.argv) > 2 else "gemini-2.5-flash"
        result = gemini(model)
    else:
        model = sys.argv[2] if len(sys.argv) > 2 else "openai/gpt-oss-120b"
        lean = "--lean" in sys.argv
        result = groq(model, LEAN if lean else PROMPT)
        which += "-lean" if lean else ""
    print(save(f"search-{which}-{model.replace('/', '_')}.json", result))
