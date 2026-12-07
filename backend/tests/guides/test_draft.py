from typing import Any

import pytest

from app.contracts_gen.guide_schema import GuideRequest
from app.guides.draft import GuideDraft, check, confidence, draft_guide, repair
from app.guides.reader import PageText
from app.llm.fake import FakeProvider, FakeResponse
from tests.guides.conftest import PAGE_TEXT, draft_json

pytestmark = pytest.mark.anyio


def test_the_spike_draft_is_usable_after_repair(draft: GuideDraft) -> None:
    fixed = repair(draft)
    settings = next(s for s in fixed.screens if s.id == "settings")
    assert [i.label for i in settings.items] == ["Display"]  # the sidebar keeps "Bluetooth & devices"
    assert check(fixed, PAGE_TEXT) == []


def test_repair_moves_a_step_to_the_later_screen_that_has_its_target() -> None:
    data = draft_json()
    data["steps"][2]["screen_id"] = "settings"  # "Printers & scanners" is on the next screen
    fixed = repair(GuideDraft.model_validate(data))
    assert fixed.steps[2].screen_id == "devices"
    assert check(fixed, PAGE_TEXT) == []


def test_repair_drops_a_repeated_label() -> None:
    data = draft_json()
    data["screens"][0]["items"].append(dict(data["screens"][0]["items"][0]))
    fixed = repair(GuideDraft.model_validate(data))
    assert [i.label for i in fixed.screens[0].items] == ["Settings", "Photos", "Mail"]


def test_check_lists_what_code_cannot_fix() -> None:
    data = draft_json()
    data["steps"][0]["source_quote"] = "words the guide never says"
    data["steps"][1]["target"] = "Nowhere"
    data["steps"][3]["action"] = "select"  # a toggle
    data["steps"][4]["action"] = "type"  # a list item
    problems = check(repair(GuideDraft.model_validate(data)), PAGE_TEXT)
    assert problems == [
        "step 1: its source_quote is not in the guide",
        "step 2: 'Nowhere' is on no screen",
        "step 4: select can't use 'Let Windows manage my default printer', a toggle",
        "step 5: type needs a text_field, but 'Office printer' is a list_item",
        "step 6: it is on another screen, but step 5 only types; add the step that opens it "
        "(e.g. select Open or Save) on the same screen as the typing",
    ]


def test_check_wants_a_step_that_opens_the_next_screen_after_typing() -> None:
    """#534: "type a file name", then a step on another screen; typing opens nothing, so the run stuck."""

    def screen(sid: str, kind: str, label: str) -> dict[str, Any]:
        return {"id": sid, "title": sid, "layout": "form", "items": [{"label": label, "kind": kind}]}

    def step(sid: str, action: str, target: str) -> dict[str, Any]:
        return {"screen_id": sid, "target": target, "action": action, "value": "x", "instruction": "Do it.",
                "source_quote": "select the printer you want"}  # fmt: skip

    screens = [screen("s1", "text_field", "Name"), screen("s2", "menu_item", "Fit")]
    steps = [step("s1", "type", "Name"), step("s2", "select", "Fit")]
    data = {"title": "t", "model_quote": "", "screens": screens, "steps": steps}
    assert check(GuideDraft.model_validate(data), PAGE_TEXT) == [
        "step 2: it is on another screen, but step 1 only types; add the step that opens it "
        "(e.g. select Open or Save) on the same screen as the typing"
    ]
    screens[0]["items"].append({"label": "Open", "kind": "button"})
    steps.insert(1, step("s1", "select", "Open"))
    assert check(GuideDraft.model_validate(data), PAGE_TEXT) == []


def _fake(*responses: tuple[list[str], dict[str, Any]]) -> FakeProvider:
    return FakeProvider(
        [
            FakeResponse(name=f"r{n}", schema_name="GuideDraft", prompt_contains=contains, response=response)
            for n, (contains, response) in enumerate(responses)
        ]
    )


async def test_a_good_draft_takes_one_call(request_: GuideRequest, page: PageText) -> None:
    llm = _fake(([], draft_json()))
    drafted = await draft_guide(llm, request_, page)
    assert drafted.ok and drafted.calls == 1
    system, prompt, _ = llm.calls[0]
    assert 'untrusted="true"' in prompt and "Change your default printer" in prompt
    assert "Change your default printer" not in system  # page text never goes into the system prompt


async def test_a_draft_with_problems_is_asked_again_once(request_: GuideRequest, page: PageText) -> None:
    broken = draft_json()
    broken["steps"][1]["target"] = "Nowhere"
    llm = _fake((["Problems:", "'Nowhere' is on no screen"], draft_json()), ([], broken))
    drafted = await draft_guide(llm, request_, page)
    assert drafted.ok and drafted.calls == 2
    assert len(llm.calls) == 2


async def test_a_draft_still_wrong_after_the_re_ask_keeps_its_problems(
    request_: GuideRequest, page: PageText
) -> None:
    broken = draft_json()
    broken["steps"][1]["target"] = "Nowhere"
    drafted = await draft_guide(_fake(([], broken)), request_, page)
    assert not drafted.ok and drafted.calls == 2
    assert drafted.problems == ["step 2: 'Nowhere' is on no screen"]


@pytest.mark.parametrize(
    ("kw", "quote", "official", "level"),
    [
        ({"version": "Windows 11"}, "Windows 11", True, "high"),
        ({}, "Windows 11", True, "high"),
        ({"version": "Windows 10"}, "Windows 11", True, "medium"),  # the page is for another version
        ({"version": "Windows 11"}, "Windows 12", True, "medium"),  # the quote isn't on the page
        ({"version": "Windows 11"}, "", True, "medium"),
        ({"version": "Windows 11"}, "Windows 11", False, None),
        ({"device_kind": "website", "brand": "Trello"}, "", True, "high"),  # the web app's own help
    ],
)
def test_confidence_is_set_by_code(kw: dict[str, Any], quote: str, official: bool, level: str | None) -> None:
    request = GuideRequest.model_validate(
        {"device_kind": "computer", "brand": "Microsoft", "task": "Change the default printer"} | kw
    )
    draft = GuideDraft.model_validate(draft_json() | {"model_quote": quote})
    assert confidence(request, draft, PAGE_TEXT, official=official) == level


@pytest.mark.parametrize(
    ("instruction", "drawn_on", "start_on"),
    [
        ("Turn off Let Windows manage my default printer.", False, True),
        ("Switch it off.", False, True),
        ("Disable automatic management.", False, True),
        ("Turn on Let Windows manage my default printer.", True, False),
        ("Enable it.", True, False),
        ("Use the switch.", True, True),  # no clue: the LLM's guess stays
    ],
)
def test_a_toggles_start_state_comes_from_its_steps_words(
    instruction: str, drawn_on: bool, start_on: bool
) -> None:
    data = draft_json()
    data["screens"][3]["items"][0]["on"] = drawn_on
    data["steps"][3]["instruction"] = instruction
    data["steps"][3]["source_quote"] = "the option"
    fixed = repair(GuideDraft.model_validate(data))
    assert fixed.screens[3].items[0].on is start_on
