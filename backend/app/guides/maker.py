"""Make a sketch guide for one request (ADR 0015): search, read, draft, check, draw. No browser run here: the
run executor records the result (`app.runs.executor`).

Either a `Prepared` sketch, or `NoSketch` with a text answer and the source when there is one. A sketch is
made only from an official page, and only when the draft passes the code checks.
"""

from dataclasses import dataclass, field
from typing import Literal

from app.contracts_gen.guide_schema import GuideRequest
from app.guides.draft import GuideDraft, confidence, draft_guide
from app.guides.official import brand_key, is_official, official_domains
from app.guides.reader import PageReader, PageText, PageUnreadableError
from app.guides.search import GuideSearch, GuideSearchError, SearchResult
from app.guides.sketch import Sketch, sketch_of
from app.llm.base import LLMError, LLMProvider, LLMRateLimitedError

MAX_PAGES = 2
"""Official results read at most: the next one is tried only when a page can't be read."""

type NoSketchReason = Literal[
    "search_failed", "no_official_page", "page_unreadable", "llm_quota", "draft_failed", "draft_unusable"
]


@dataclass(frozen=True)
class Source:
    url: str
    title: str

    def as_json(self) -> dict[str, str]:
        return {"url": self.url, "title": self.title}


@dataclass(frozen=True)
class Prepared:
    sketch: Sketch
    source: Source
    confidence_level: Literal["high", "medium"]
    llm_calls: int


@dataclass(frozen=True)
class NoSketch:
    reason: NoSketchReason
    answer: str
    """What the user is told instead, with the source when one was found."""
    source: Source | None = None
    draft: GuideDraft | None = None
    problems: list[str] = field(default_factory=list)
    llm_calls: int = 0


class GuideMaker:
    def __init__(
        self, search: GuideSearch, reader: PageReader, llm: LLMProvider, *, max_pages: int = MAX_PAGES
    ) -> None:
        self._search = search
        self._reader = reader
        self._llm = llm
        self._max_pages = max_pages

    async def make(self, request: GuideRequest, *, site: str | None = None) -> Prepared | NoSketch:
        """`site`: a hybrid guide's host (#533). Its own domain counts as official, and the sketch
        shows it."""
        what = f"{request.brand} {request.task}".strip()
        try:
            found = await self._search.search(request)
        except GuideSearchError as e:
            message = f"Krama couldn't search for a guide right now ({e}). Try again later."
            return NoSketch("search_failed", message)
        domains = official_domains(request, site)
        official = [r for r in found.results if is_official(r.url, domains)][: self._max_pages]
        if not official:
            return NoSketch(
                "no_official_page",
                f"Krama couldn't find {request.brand}'s own guide for this, so it won't guess the steps. "
                f"Look for {what!r} on {domains[0] if domains else "the maker's support site"}.",
            )
        page, result = await self._first_readable(official)
        if page is None:
            first = official[0]
            source = Source(first.url, first.title or first.url)
            return NoSketch(
                "page_unreadable",
                f"Krama found {request.brand}'s guide but couldn't read it. Follow it here: {first.url}",
                source,
            )
        source = Source(page.url, page.title or (result.title if result else "") or page.url)
        try:
            drafted = await draft_guide(self._llm, request, page)
        except LLMRateLimitedError:
            return NoSketch("llm_quota", _see(source, "The LLM is out of quota for today."), source)
        except LLMError:
            return NoSketch("draft_failed", _see(source, "Krama couldn't turn the guide into steps."), source)
        if not drafted.ok or drafted.draft is None:
            steps = [s.instruction for s in drafted.draft.steps] if drafted.draft else []
            return NoSketch(
                "draft_unusable",
                _see(source, "Krama couldn't draw these steps reliably, so here they are as text.", steps),
                source,
                drafted.draft,
                drafted.problems,
                drafted.calls,
            )
        level = confidence(request, drafted.draft, page.text, official=True)
        assert level is not None  # official is True
        shown = (site or f"{brand_key(request.brand)}.com") if request.device_kind == "website" else ""
        sketch = sketch_of(drafted.draft, request.device_kind, shown)
        return Prepared(sketch, source, level, drafted.calls)

    async def _first_readable(
        self, results: list[SearchResult]
    ) -> tuple[PageText | None, SearchResult | None]:
        for result in results:
            try:
                return await self._reader.read(result.url), result
            except PageUnreadableError:
                continue
        return None, None


def _see(source: Source, lead: str, steps: list[str] | None = None) -> str:
    lines = [lead]
    if steps:
        lines += [f"{n}. {s}" for n, s in enumerate(steps, 1)]
    lines.append(f"Source: {source.title} ({source.url})")
    return "\n".join(lines)
