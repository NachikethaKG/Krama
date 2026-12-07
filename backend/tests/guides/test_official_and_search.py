import json

import httpx
import pytest

from app.contracts_gen.guide_schema import GuideRequest
from app.guides.official import brand_key, brand_of_site, is_official, official_domains, site_domain
from app.guides.search import GroqGuideSearch, GuideSearchError, device_of, results_of

pytestmark = pytest.mark.anyio


def req(**kw: object) -> GuideRequest:
    base: dict[str, object] = {"device_kind": "tv", "brand": "Samsung", "task": "Connect to Wi-Fi"}
    return GuideRequest.model_validate(base | kw)


def test_brand_key_is_the_first_word() -> None:
    assert brand_key("Google Pixel") == "google"
    assert brand_key("  HP ") == "hp"
    assert brand_key("!!") == ""


def test_official_domains_come_from_the_table_else_the_brand() -> None:
    assert official_domains(req(brand="Trello", device_kind="website")) == ("atlassian.com", "trello.com")
    assert official_domains(req(brand="Acme Widgets")) == ("acme.com",)


def test_a_program_named_by_its_maker_and_product_finds_the_makers_domain() -> None:
    """#534: the first word gave visual.com and mozilla.com."""
    assert official_domains(req(brand="Visual Studio Code")) == ("visualstudio.com", "microsoft.com")
    assert official_domains(req(brand="Mozilla Firefox")) == ("mozilla.org",)
    vscode = official_domains(req(brand="VS Code"))
    assert is_official("https://code.visualstudio.com/docs/getstarted/themes", vscode)
    assert is_official("https://support.mozilla.org/en-US/kb/how-to-set-the-home-page", ("mozilla.org",))


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://www.samsung.com/us/support/answer/1", True),
        ("https://samsung.com/x", True),
        ("http://www.samsung.com/x", False),  # https only
        ("https://evilsamsung.com/x", False),
        ("https://samsung.com.evil.example/x", False),
        ("https://www.reddit.com/r/samsung", False),
    ],
)
def test_is_official(url: str, ok: bool) -> None:
    assert is_official(url, ("samsung.com",)) is ok


def test_device_of_names_what_the_guide_is_for() -> None:
    assert device_of(req(model="QN90B 2022")) == "Samsung smart TV, QN90B 2022"


def test_results_come_from_executed_tools_not_the_reply() -> None:
    data = {
        "choices": [
            {
                "message": {
                    "content": "https://made-up.example/answer",
                    "executed_tools": [
                        {
                            "search_results": {
                                "results": [
                                    {"url": "https://www.samsung.com/a", "title": "A"},
                                    {"url": "https://www.samsung.com/a", "title": "A again"},
                                    {"url": "https://forum.example/b", "title": "B"},
                                ]
                            }
                        },
                        {"output": "See https://www.samsung.com/c. and (https://x.example/d)"},
                    ],
                }
            }
        ]
    }
    urls = [r.url for r in results_of(data)]
    assert urls == ["https://www.samsung.com/a", "https://forum.example/b", "https://www.samsung.com/c",
                    "https://x.example/d"]  # fmt: skip


async def test_groq_search_sends_the_lean_prompt_and_falls_back_on_429() -> None:
    sent: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        if body["model"] == "first":
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        found = {"results": [{"url": "https://www.samsung.com/a", "title": "A"}]}
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "", "executed_tools": [{"search_results": found}]}}],
                "usage": {"prompt_tokens": 3000, "completion_tokens": 100},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        search = GroqGuideSearch("key", models=["first", "second"], client=client)
        outcome = await search.search(req())

    assert [b["model"] for b in sent] == ["first", "second"]
    assert sent[0]["tools"] == [{"type": "browser_search"}] and sent[0]["tool_choice"] == "required"
    content = sent[0]["messages"][0]["content"]  # type: ignore[index]
    assert "Do not open any page" in content and "Connect to Wi-Fi" in content
    assert outcome.model == "second" and outcome.tokens == 3100
    assert [r.url for r in outcome.results] == ["https://www.samsung.com/a"]


async def test_groq_search_raises_on_a_bad_request_and_without_a_key() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "bad"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(GuideSearchError, match="HTTP 400"):
            await GroqGuideSearch("key", models=["m"], client=client).search(req())
    with pytest.raises(GuideSearchError, match="GROQ_API_KEY"):
        await GroqGuideSearch("").search(req())


def test_a_hybrid_sites_own_domain_is_official_and_names_the_brand() -> None:
    """#533: a web app's help lives on its own domain, whatever its TLD."""
    assert site_domain("www.trello.com") == "trello.com"
    assert site_domain("app.linear.app:443") == "linear.app"
    assert site_domain("www.bbc.co.uk") == "bbc.co.uk"
    assert site_domain("127.0.0.1") == "127.0.0.1" and site_domain("localhost") == "localhost"
    assert brand_of_site("www.trello.com") == "Trello"
    request = GuideRequest(device_kind="website", brand="Linear", task="Create an issue")
    domains = official_domains(request, "app.linear.app")
    assert domains[0] == "linear.app"
    assert is_official("https://linear.app/docs/creating-issues", domains)
    assert not is_official("https://linear.app.evil.example/docs", domains)
