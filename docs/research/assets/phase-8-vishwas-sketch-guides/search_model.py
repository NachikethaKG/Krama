"""R4: can a model-specific search find a High source for the TV task (the generic Samsung pages are Medium)?

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/search_model.py

The lean search (search.py --lean) with the user's exact model and year, asking for the maker's manual
(e-Manual) page instead of a generic help article. Writes results/search-tv-model.json.
"""

import time

import httpx
from common import env, is_official, save

PROMPT = (
    "Search the web once for the maker's own manual or help page for this exact TV model and year that says "
    "how to connect it to a Wi-Fi network (Samsung publishes an e-Manual per model year). Do not open any "
    "page; judge from the search results.\n\n"
    "Device: Samsung QN90B Neo QLED, 2022 model\n\n"
    "Reply with only the URL of the best official result."
)


def main() -> None:
    t0 = time.perf_counter()
    r = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {env('GROQ_API_KEY')}"},
        json={
            "model": "openai/gpt-oss-20b",
            "messages": [{"role": "user", "content": PROMPT}],
            "tools": [{"type": "browser_search"}],
            "tool_choice": "required",
        },
        timeout=120,
    )
    data = r.json()
    if r.status_code != 200:
        print(r.status_code, str(data)[:300])
        return
    message = data["choices"][0]["message"]
    sources = []
    for tool in message.get("executed_tools") or []:
        for res in (tool.get("search_results") or {}).get("results") or []:
            sources.append({"title": res.get("title", ""), "url": res.get("url", "")})
    usage = data.get("usage") or {}
    result = {
        "seconds": round(time.perf_counter() - t0, 1),
        "answer": (message.get("content") or "")[:500],
        "sources": sources[:10],
        "official": [s["url"] for s in sources if is_official(s["url"], "samsung.com")][
            :5
        ],
        "tokens_in": usage.get("prompt_tokens"),
        "tokens_out": usage.get("completion_tokens"),
    }
    print(result)
    save("search-tv-model.json", result)


if __name__ == "__main__":
    main()
