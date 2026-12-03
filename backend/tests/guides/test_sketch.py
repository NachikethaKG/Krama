import re
from urllib.parse import urlsplit

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Route, async_playwright

from app.agent import ActionExecutor
from app.contracts_gen.common_schema import Action, Target
from app.guides.draft import GuideDraft, repair
from app.guides.sketch import FONT_FILE, FONT_PATH, ORIGIN, Sketch, plan_steps, serve, sketch_of
from tests.guides.conftest import draft_json

pytestmark = pytest.mark.anyio


@pytest.fixture
def sketch(draft: GuideDraft) -> Sketch:
    return sketch_of(repair(draft), "computer")


def test_screens_get_plain_ids(sketch: Sketch) -> None:
    assert [s.id for s in sketch.draft.screens] == ["s1", "s2", "s3", "s4", "s5"]
    assert [s.screen_id for s in sketch.draft.steps] == ["s1", "s2", "s3", "s4", "s4", "s5"]
    assert sketch.start_path == "/s1"


def test_plan_steps_say_what_each_step_proves(sketch: Sketch) -> None:
    steps = plan_steps(sketch.draft)
    assert [(s.action.type, s.target.role, s.target.name) for s in steps] == [
        ("click", "button", "Settings"),
        ("click", "button", "Bluetooth & devices"),
        ("click", "button", "Printers & scanners"),
        ("click", "switch", "Let Windows manage my default printer"),
        ("click", "button", "Office printer"),
        ("click", "button", "Set as default"),
    ]
    assert [s.expected_state.url_matches for s in steps] == [
        "^/s2\\?step=1$", "^/s3\\?step=2$", "^/s4\\?step=3$", "^/s4\\?step=4$", "^/s5\\?step=5$",
        "^/s5\\?step=6$",
    ]  # fmt: skip
    assert steps[3].expected_state.checked is None  # turned off: the URL proves the click
    assert all(s.risk == "low" for s in steps)


def test_a_turned_on_toggle_is_checked_and_a_typed_value_is_a_field_value() -> None:
    data = draft_json()
    data["screens"][3]["items"][0]["on"] = False
    data["steps"][3]["instruction"] = "Turn on Let Windows manage my default printer."
    data["screens"][3]["items"].append({"label": "Printer name", "kind": "text_field"})
    data["steps"].insert(
        4,
        {"screen_id": "printers", "target": "Printer name", "action": "type", "value": "Office",
         "instruction": "Type a name.", "source_quote": "Select the printer you want"},
    )  # fmt: skip
    steps = plan_steps(sketch_of(repair(GuideDraft.model_validate(data)), "computer").draft)
    toggle, typed = steps[3], steps[4]
    assert toggle.expected_state.checked is not None
    assert toggle.expected_state.checked[0].name == "Let Windows manage my default printer"
    assert typed.action.type == "fill" and typed.action.value == "Office"
    assert typed.expected_state.field_values is not None
    assert typed.expected_state.field_values[0].value == "Office"


def test_labels_are_escaped_and_pages_have_no_script() -> None:
    data = draft_json()
    data["screens"][0]["items"][1]["label"] = '<script>alert("x")</script>'
    data["screens"][0]["title"] = "<img src=x onerror=alert(1)>"
    sketch = sketch_of(repair(GuideDraft.model_validate(data)), "phone")
    html = sketch.pages()["/s1"]
    assert "<script" not in html and "<img" not in html
    assert "&lt;script&gt;" in html
    assert "Sketch · your screen should look roughly like this" in html


def test_only_the_next_steps_controls_are_live(sketch: Sketch) -> None:
    first = sketch.page("/s4", "step=3")
    assert first is not None
    # Step 4 (the toggle) is live; step 5 (the printer) waits for it.
    assert '<form action="/s4" method="get"><input type="hidden" name="step" value="4">' in first
    assert 'value="5"' not in first
    assert 'aria-checked="true"' in first
    after = sketch.page("/s4", "step=4")
    assert after is not None and 'aria-checked="false"' in after
    assert '<form action="/s5" method="get"><input type="hidden" name="step" value="5">' in after
    assert sketch.page("/s9") is None
    assert sketch.page("/s1", "step=99") == sketch.page("/s1")  # an impossible step count draws the start


async def test_the_plan_runs_on_the_sketch_by_exact_role_and_name(sketch: Sketch) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})

        async def handle(route: Route) -> None:
            await serve(sketch, route)

        await context.route("**/*", handle)
        page = await context.new_page()
        await page.goto(ORIGIN + sketch.start_path)
        executor = ActionExecutor(page, exact=True)
        for step in plan_steps(sketch.draft):
            result = await executor.execute(step.action, step.target, instruction=step.instruction_text)
            assert result.ok, (step.seq, result.error)
            parts = urlsplit(page.url)
            path = f"{parts.path}?{parts.query}"
            assert re.match(step.expected_state.url_matches or "", path), (step.seq, path)
        # Every other host is blocked.
        with pytest.raises(PlaywrightError, match=r"ERR_FAILED|ERR_ABORTED"):
            await page.goto("https://example.com/")
        await browser.close()


async def test_exact_mode_does_not_find_a_partial_name(sketch: Sketch) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        html = sketch.page("/s1")
        assert html is not None
        await page.set_content(html)
        executor = ActionExecutor(page, exact=True)
        result = await executor.execute(Action(type="click"), Target(role="button", name="Setting"))
        assert not result.ok and result.error is not None
        assert result.error.code in ("target_not_found", "timeout")
        await browser.close()


async def test_the_screens_use_the_bundled_handwriting_font(sketch: Sketch) -> None:
    """#532: Patrick Hand (OFL, app/guides/fonts) is served on the sketch origin: every machine draws the
    same."""
    assert FONT_FILE.is_file() and (FONT_FILE.parent / "OFL.txt").is_file()
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})

        async def handle(route: Route) -> None:
            await serve(sketch, route)

        await context.route("**/*", handle)
        page = await context.new_page()
        await page.goto(ORIGIN + sketch.start_path)
        await page.evaluate("document.fonts.ready")
        assert await page.evaluate("document.fonts.check('16px \"Krama Hand\"')")
        content_type = "(path) => fetch(path).then((r) => r.headers.get('content-type'))"
        kind = await page.evaluate(content_type, FONT_PATH)
        assert kind == "font/ttf"
        await browser.close()
