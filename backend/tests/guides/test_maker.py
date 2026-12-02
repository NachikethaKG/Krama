from typing import Any

import pytest

from app.contracts_gen.guide_schema import GuideRequest
from app.guides.maker import GuideMaker, NoSketch, Prepared
from app.guides.reader import PageText, PageUnreadableError
from app.guides.search import FakeGuideSearch, SearchResult
from app.llm.base import LLMRateLimitedError
from app.llm.fake import FakeProvider, FakeResponse
from tests.guides.conftest import PAGE_TEXT, draft_json

pytestmark = pytest.mark.anyio

OFFICIAL = "https://support.microsoft.com/en-us/windows/change-your-default-printer"
OTHER_OFFICIAL = "https://learn.microsoft.com/printers"


class FakeReader:
    def __init__(self, broken: tuple[str, ...] = ()) -> None:
        self.broken = broken
        self.read_urls: list[str] = []

    async def read(self, url: str) -> PageText:
        self.read_urls.append(url)
        if url in self.broken:
            raise PageUnreadableError("bot check")
        return PageText(url=url, title="Change your default printer in Windows", text=PAGE_TEXT)


def llm(response: dict[str, Any] | None = None) -> FakeProvider:
    return FakeProvider([FakeResponse(name="d", schema_name="GuideDraft", response=response or draft_json())])


def search(*urls: str) -> FakeGuideSearch:
    return FakeGuideSearch([SearchResult(url=u, title="") for u in urls])


async def test_a_guide_from_the_first_official_result(request_: GuideRequest) -> None:
    reader = FakeReader()
    maker = GuideMaker(search("https://www.reddit.com/r/windows", OFFICIAL), reader, llm())
    made = await maker.make(request_)
    assert isinstance(made, Prepared)
    assert reader.read_urls == [OFFICIAL]  # the forum is never read
    assert made.source.url == OFFICIAL and made.confidence_level == "high" and made.llm_calls == 1
    assert made.sketch.frame == "desktop" and len(made.sketch.draft.steps) == 6


async def test_an_unreadable_page_moves_on_to_the_next_official_one(request_: GuideRequest) -> None:
    reader = FakeReader(broken=(OFFICIAL,))
    made = await GuideMaker(search(OFFICIAL, OTHER_OFFICIAL), reader, llm()).make(request_)
    assert isinstance(made, Prepared) and made.source.url == OTHER_OFFICIAL


async def test_no_official_page_means_no_sketch(request_: GuideRequest) -> None:
    fake = llm()
    made = await GuideMaker(search("https://www.reddit.com/r/windows"), FakeReader(), fake).make(request_)
    assert isinstance(made, NoSketch) and made.reason == "no_official_page"
    assert "microsoft.com" in made.answer
    assert fake.calls == []


async def test_a_draft_still_wrong_after_the_re_ask_is_answered_as_text(request_: GuideRequest) -> None:
    broken = draft_json()
    broken["steps"][1]["target"] = "Nowhere"
    made = await GuideMaker(search(OFFICIAL), FakeReader(), llm(broken)).make(request_)
    assert isinstance(made, NoSketch) and made.reason == "draft_unusable" and made.llm_calls == 2
    assert "1. Open Settings from the Start menu." in made.answer
    assert OFFICIAL in made.answer
    assert made.problems == ["step 2: 'Nowhere' is on no screen"]


async def test_search_failure_and_llm_quota_are_reasons(request_: GuideRequest) -> None:
    failing = FakeGuideSearch(error="HTTP 503")
    made = await GuideMaker(failing, FakeReader(), llm()).make(request_)
    assert isinstance(made, NoSketch) and made.reason == "search_failed"

    class OutOfQuota:
        async def generate(self, **_kw: Any) -> Any:
            raise LLMRateLimitedError("quota")

    made = await GuideMaker(search(OFFICIAL), FakeReader(), OutOfQuota()).make(request_)
    assert isinstance(made, NoSketch) and made.reason == "llm_quota" and made.source is not None


async def test_a_website_guide_draws_the_apps_own_host() -> None:
    request = GuideRequest(device_kind="website", brand="Trello", task="Create a new board")
    url = "https://support.atlassian.com/trello/docs/creating-a-new-board/"
    made = await GuideMaker(search(url), FakeReader(), llm()).make(request)
    assert isinstance(made, Prepared) and made.confidence_level == "high"
    assert made.sketch.site == "trello.com"
    assert "trello.com" in made.sketch.pages()["/s1"]
