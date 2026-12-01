"""Controls without a name of their own, named by the text beside them (#482). Without vision: on the
free tier the Gemini vision quota is often spent, and Habitica, the-internet and MusicBrainz all have them."""

import pytest
from playwright.async_api import Page, Route

from app.agent import ActionExecutor, PlaywrightSession, SessionConfig
from app.contracts_gen.common_schema import Action, Target
from tests.agent.conftest import FAKE_SITE

pytestmark = pytest.mark.anyio


async def opened(session: PlaywrightSession, body: str) -> Page:
    html = f"<title>Page</title><main>{body}</main>"

    async def serve(route: Route) -> None:
        await route.fulfill(status=200, content_type="text/html", body=html)

    await session.context.route(f"{FAKE_SITE}/**", serve)
    await session.page.goto("/")
    return session.page


async def checked(page: Page) -> list[bool]:
    result: list[bool] = await page.locator("input[type=checkbox]").evaluate_all(
        "els => els.map(e => e.checked)"
    )
    return result


async def test_an_unnamed_checkbox_is_the_one_in_the_row_of_its_text() -> None:
    # Habitica: the to-do's text opens its edit dialog; its checkbox has no name.
    rows = """<ul>
      <li><input type="checkbox"> <span onclick="window.opened='milk'">Buy milk</span></li>
      <li><input type="checkbox"> <span onclick="window.opened='plants'">Water the plants</span></li>
    </ul>"""
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, rows)

        result = await ActionExecutor(page).execute(
            Action(type="click"), Target(role="checkbox", name="Water the plants")
        )

        assert result.ok, result.error
        assert result.strategy == "near"
        assert await checked(page) == [False, True]
        assert await page.evaluate("window.opened") is None  # the text itself was not clicked


async def test_text_beside_the_checkbox_in_the_same_form() -> None:
    # the-internet's Checkboxes example: two checkboxes, each followed by a bare text node.
    form = (
        '<form id="checkboxes"><input type="checkbox"> checkbox 1<br>'
        '<input type="checkbox" checked> checkbox 2</form>'
    )
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, form)

        result = await ActionExecutor(page).execute(
            Action(type="click"), Target(role="checkbox", name="checkbox 1")
        )

        assert result.ok, result.error
        assert await checked(page) == [True, True]


async def test_an_unlabelled_dropdown_is_the_one_offering_the_option() -> None:
    # MusicBrainz's search type: a select with no label at all, next to the search box.
    header = """<input type="search" aria-label="Query">
      <select><option>Artist</option><option>Release group</option></select>"""
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, header)

        result = await ActionExecutor(page).execute(
            Action(type="select", value="Release group"), Target(role="combobox", name="Release group")
        )

        assert result.ok, result.error
        assert await page.locator("select").input_value() == "Release group"


@pytest.mark.parametrize(
    "body",
    [
        # Two checkboxes equally close to the text: no guess.
        '<p><input type="checkbox"> Remember me <input type="checkbox"></p>',
        # The text is far from any checkbox.
        '<p>Remember me</p><div style="height:900px"></div><input type="checkbox">',
    ],
)
async def test_no_guess_when_no_control_is_clearly_the_one(body: str) -> None:
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, body)

        result = await ActionExecutor(page).execute(
            Action(type="click"), Target(role="checkbox", name="Remember me")
        )

        assert not result.ok
        assert not any(await checked(page))


async def test_a_named_checkbox_still_wins() -> None:
    body = '<label><input type="checkbox"> Water the plants</label><p><input type="checkbox"> other</p>'
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, body)

        result = await ActionExecutor(page).execute(
            Action(type="click"), Target(role="checkbox", name="Water the plants")
        )

        assert result.ok and result.strategy == "role"
        assert await checked(page) == [True, False]


async def test_a_link_that_renders_after_text_with_its_name_is_still_the_one_clicked() -> None:
    # crates.io (#482): "Search Results for 'tokio'" shows first, the result link "tokio" a moment later.
    # Clicking the heading's text did nothing, so the replay failed.
    body = """<h1>Search Results for 'tokio'</h1><div id="results"></div>
      <script>setTimeout(() => {
        document.getElementById('results').innerHTML = '<a href="#crate" onclick="window.opened=1">tokio</a>';
      }, 800)</script>"""
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, body)

        result = await ActionExecutor(page).execute(Action(type="click"), Target(role="link", name="tokio"))

        assert result.ok, result.error
        assert result.strategy == "role"
        assert await page.evaluate("window.opened") == 1


async def test_text_alone_still_works_when_no_element_has_the_role() -> None:
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, '<span onclick="window.opened=1">Save draft</span>')

        result = await ActionExecutor(page).execute(
            Action(type="click"), Target(role="button", name="Save draft")
        )

        assert result.ok and result.strategy == "text"
        assert await page.evaluate("window.opened") == 1


@pytest.mark.parametrize(("path", "opened"), [("/demo/notes", "repo"), ("/", None)])
async def test_of_two_same_named_links_the_one_inside_this_page(path: str, opened: str | None) -> None:
    # Codeberg and Gitea (#482): the site's "Issues" in the top bar and the repository's "Issues" tab.
    # On the home page every link is "inside", so nothing is picked there (vision would decide).
    html = """<title>Page</title>
      <nav><a href="/issues" onclick="window.opened='site';return false">Issues</a></nav>
      <main><a href="/demo/notes/issues" onclick="window.opened='repo';return false">Issues</a></main>"""
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:

        async def serve(route: Route) -> None:
            await route.fulfill(status=200, content_type="text/html", body=html)

        await session.context.route(f"{FAKE_SITE}/**", serve)
        page = session.page
        await page.goto(path)

        result = await ActionExecutor(page).execute(Action(type="click"), Target(role="link", name="Issues"))

        assert result.ok is (opened is not None)
        assert await page.evaluate("window.opened") == opened


async def test_same_named_links_to_the_same_place_are_one_choice() -> None:
    # Gitea's dashboard (#482): the repository in the activity feed and in the repository list.
    body = """<a href="/demo/bench-issues" onclick="window.opened='feed';return false">demo/bench-issues</a>
      <a href="/demo/bench-issues" onclick="window.opened='list';return false">demo/bench-issues</a>"""
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, body)

        result = await ActionExecutor(page).execute(
            Action(type="click"), Target(role="link", name="demo/bench-issues")
        )

        assert result.ok, result.error
        assert await page.evaluate("window.opened") == "feed"


async def test_a_navigate_never_looks_for_the_target_left_on_it() -> None:
    # The model went around an ambiguous link with a navigate, but kept the link as its target (#482).
    body = '<a href="/demo/x">demo/x</a><a href="/other/demo/x">demo/x</a>'
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:
        page = await opened(session, body)

        result = await ActionExecutor(page).execute(
            Action(type="navigate", value="/demo/x"), Target(role="link", name="demo/x")
        )

        assert result.ok, result.error
        assert page.url.endswith("/demo/x")


async def test_a_lone_text_match_never_beats_several_links_with_the_name() -> None:
    # Gitea (#482): two links named "Issues", and one element whose text is just "Issues" elsewhere. The text
    # match won, so the click landed on the repository header and nothing happened.
    html = """<title>Page</title><nav><a href="/issues">Issues</a></nav>
      <div onclick="window.opened='header'"><span>Issues</span></div>
      <main><a href="/demo/repo/issues" onclick="window.opened='repo';return false">Issues</a></main>"""
    async with PlaywrightSession(SessionConfig(base_url=FAKE_SITE)) as session:

        async def serve(route: Route) -> None:
            await route.fulfill(status=200, content_type="text/html", body=html)

        await session.context.route(f"{FAKE_SITE}/**", serve)
        page = session.page
        await page.goto("/demo/repo")

        result = await ActionExecutor(page).execute(Action(type="click"), Target(role="link", name="Issues"))

        assert result.ok, result.error
        assert await page.evaluate("window.opened") == "repo"
