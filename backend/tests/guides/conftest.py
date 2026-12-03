"""A sketch-guide draft and its help page, like the spike's Windows 11 default-printer guide (#500)."""

from typing import Any

import pytest

from app.contracts_gen.guide_schema import GuideRequest
from app.guides.draft import GuideDraft
from app.guides.reader import PageText

PAGE_TEXT = (
    """Change your default printer in Windows

Applies to Windows 11

To choose a default printer, select Start > Settings. Go to Bluetooth & devices > Printers & scanners.
Turn off Let Windows manage my default printer. Select the printer you want, and then select Set as default.
If you don't see Set as default, the Let Windows manage my default printer option may be turned on.
"""
    + "More help text about printers and scanners. " * 10
)


def draft_json() -> dict[str, Any]:
    return {
        "title": "Change the default printer in Windows 11",
        "model_quote": "Windows 11",
        "screens": [
            {
                "id": "start",
                "title": "Start",
                "layout": "grid",
                "sidebar": [],
                "items": [
                    {"label": "Settings", "kind": "button", "icon": "gear"},
                    {"label": "Photos", "kind": "button", "icon": "picture"},
                    {"label": "Mail", "kind": "button"},
                ],
            },
            {
                "id": "settings",
                "title": "Settings",
                "layout": "sidebar",
                "sidebar": ["System", "Bluetooth & devices", "Network & internet"],
                "items": [
                    {"label": "Bluetooth & devices", "kind": "menu_item"},
                    {"label": "Display", "kind": "menu_item", "icon": "display"},
                ],
            },
            {
                "id": "devices",
                "title": "Bluetooth & devices",
                "layout": "list",
                "sidebar": [],
                "items": [
                    {"label": "Devices", "kind": "menu_item"},
                    {"label": "Printers & scanners", "kind": "menu_item", "icon": "printer", "detail": "",
                     "on": False},
                ],
            },
            {
                "id": "printers",
                "title": "Printers & scanners",
                "layout": "list",
                "sidebar": [],
                "items": [
                    {"label": "Let Windows manage my default printer", "kind": "toggle", "icon": "",
                     "detail": "", "on": True},
                    {"label": "Office printer", "kind": "list_item", "icon": "printer"},
                ],
            },
            {
                "id": "printer",
                "title": "Office printer",
                "layout": "list",
                "sidebar": [],
                "items": [
                    {"label": "Set as default", "kind": "button"},
                    {"label": "Printing preferences", "kind": "menu_item"},
                ],
            },
        ],
        "steps": [
            {"screen_id": "start", "target": "Settings", "action": "select", "value": "",
             "instruction": "Open Settings from the Start menu.", "source_quote": "select Start > Settings",
             "risky": False},
            {"screen_id": "settings", "target": "Bluetooth & devices", "action": "select", "value": "",
             "instruction": "Select Bluetooth & devices.", "source_quote": "Go to Bluetooth & devices",
             "risky": False},
            {"screen_id": "devices", "target": "Printers & scanners", "action": "select", "value": "",
             "instruction": "Select Printers & scanners.", "source_quote": "Printers & scanners",
             "risky": False},
            {"screen_id": "printers", "target": "Let Windows manage my default printer", "action": "toggle",
             "value": "", "instruction": "Turn off Let Windows manage my default printer.",
             "source_quote": "Turn off Let Windows manage my default printer", "risky": False},
            {"screen_id": "printers", "target": "Office printer", "action": "select", "value": "",
             "instruction": "Select your printer.", "source_quote": "Select the printer you want",
             "risky": False},
            {"screen_id": "printer", "target": "Set as default", "action": "select", "value": "",
             "instruction": "Select Set as default.", "source_quote": "then select Set as default",
             "risky": False},
        ],
    }  # fmt: skip


@pytest.fixture
def draft() -> GuideDraft:
    return GuideDraft.model_validate(draft_json())


@pytest.fixture
def page() -> PageText:
    return PageText(
        url="https://support.microsoft.com/en-us/windows/change-your-default-printer",
        title="Change your default printer in Windows",
        text=PAGE_TEXT,
    )


@pytest.fixture
def request_() -> GuideRequest:
    return GuideRequest(
        device_kind="computer", brand="Microsoft", version="Windows 11", task="Change the default printer"
    )
