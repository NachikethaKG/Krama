"""Find the maker's official help page with one lean web search (ADR 0015 §2, spike R1).

Groq's `gpt-oss` models have a built-in `browser_search` tool (the free key has no `compound` models; Gemini's
Google Search grounding answers 429 on the free key). A prompt that lets the model open pages used up to 189k
tokens; the lean one ("search once, don't open pages, reply with only the URL") used 3-6k and put the official
page first 4 times out of 4. The results come from `executed_tools`, never from the reply's text.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.contracts_gen.guide_schema import GuideRequest

SEARCH_MODELS: tuple[str, ...] = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
"""20b first: it was as good as 120b at this, and 120b's 200k tokens a day go to the drafts."""

LEAN = (
    "Search the web once for the device or software maker's own official help page that explains, step by "
    "step, how to do this task. Do not open any page; judge from the search results. Prefer the maker's "
    "support site over forums, blogs and videos.\n\n"
    "Task: {task}\nDevice: {device}\n\n"
    "Reply with only the URL of the best official result."
)


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str


@dataclass(frozen=True)
class SearchOutcome:
    results: list[SearchResult]
    model: str | None = None
    tokens: int = 0


class GuideSearchError(Exception):
    """The search couldn't run (no key, quota, the service down)."""


class GuideSearch(Protocol):
    async def search(self, request: GuideRequest) -> SearchOutcome:
        """Search results in the search engine's order. Raises `GuideSearchError`."""
        ...


DEVICE_WORDS = {"tv": "smart TV", "phone": "phone", "computer": "computer", "website": "web app"}


def device_of(request: GuideRequest) -> str:
    """`Samsung tv QN90B 2022, Tizen`: what the guide is for, in words."""
    what = DEVICE_WORDS[request.device_kind]
    parts = [f"{request.brand} {what}", request.model or "", request.version or ""]
    return ", ".join(p for p in parts if p)


class GroqGuideSearch:
    """The lean `browser_search` call, on each of `models` in turn until one answers."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.groq.com/openai/v1",
        models: Sequence[str] = SEARCH_MODELS,
        timeout_s: float = 90.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._models = list(models)
        self._timeout_s = timeout_s
        self._client = client

    async def search(self, request: GuideRequest) -> SearchOutcome:
        if not self._key and self._client is None:
            raise GuideSearchError("Sketch guides need GROQ_API_KEY")
        prompt = LEAN.format(task=request.task, device=device_of(request))
        problems: list[str] = []
        for model in self._models:
            body = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "tools": [{"type": "browser_search"}],
                "tool_choice": "required",
            }
            try:
                response = await self._post(body)
            except httpx.HTTPError as e:
                problems.append(f"{model}: {type(e).__name__}")
                continue
            if response.status_code in (429, 498) or response.status_code >= 500:
                problems.append(f"{model}: HTTP {response.status_code}")
                continue
            if response.status_code != 200:
                raise GuideSearchError(f"The search failed (HTTP {response.status_code})")
            data = response.json()
            usage = data.get("usage") or {}
            tokens = int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)
            return SearchOutcome(results=results_of(data), model=model, tokens=tokens)
        raise GuideSearchError("The search is unavailable: " + "; ".join(problems))

    async def _post(self, body: dict[str, Any]) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._key}"}
        if self._client is not None:
            return await self._client.post(self._url, json=body, headers=headers, timeout=self._timeout_s)
        async with httpx.AsyncClient() as client:
            return await client.post(self._url, json=body, headers=headers, timeout=self._timeout_s)


def results_of(data: dict[str, Any]) -> list[SearchResult]:
    """The searched pages, in order, once each: `executed_tools[].search_results.results`, else every URL in
    the tool's text output. The reply's own text is ignored (the model may make a URL up)."""
    choices = data.get("choices") or [{}]
    message = choices[0].get("message") or {}
    out: list[SearchResult] = []
    for tool in message.get("executed_tools") or []:
        found = (tool.get("search_results") or {}).get("results") or []
        if found:
            out.extend(
                SearchResult(url=str(r.get("url") or ""), title=str(r.get("title") or "")) for r in found
            )
        else:
            out.extend(SearchResult(url=u, title="") for u in _urls(str(tool.get("output") or "")))
    seen: set[str] = set()
    unique = []
    for r in out:
        if r.url and r.url not in seen:
            seen.add(r.url)
            unique.append(r)
    return unique


def _urls(text: str) -> list[str]:
    return [u.rstrip(".,;") for u in re.findall(r"https?://[^\s\)\]\"'<>]+", text)]


class FakeGuideSearch:
    """Tests: fixed results, and the requests it was asked."""

    def __init__(self, results: Sequence[SearchResult] = (), *, error: str | None = None) -> None:
        self._results = list(results)
        self._error = error
        self.requests: list[GuideRequest] = []

    async def search(self, request: GuideRequest) -> SearchOutcome:
        self.requests.append(request)
        if self._error is not None:
            raise GuideSearchError(self._error)
        return SearchOutcome(results=list(self._results), model="fake")
