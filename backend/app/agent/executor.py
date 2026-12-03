import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import FloatRect, Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from pydantic import BaseModel, ConfigDict

from app.agent.candidates import Candidate, describe_element, role_candidates
from app.agent.context import ElementContext, element_context
from app.agent.vision import VisionLocator
from app.contracts_gen.common_schema import Action, ActionType, BoundingBox, ScrollOffset, Target
from app.llm import LLMAttempt

type ActionErrorCode = Literal[
    "invalid_action", "target_not_found", "ambiguous_target", "timeout", "action_failed"
]
type LocatorStrategy = Literal["role", "label", "text", "selector", "form", "vision", "near"]
"""How the target was found: ARIA role + name, aria-label/<label>, visible text, CSS selector, or among
several role/text matches: the one in the form the previous step filled in, or a vision pick."""

_NEEDS_TARGET: frozenset[str] = frozenset({"click", "fill", "select"})
_NEEDS_VALUE: frozenset[str] = frozenset({"fill", "select", "navigate", "press"})


class ActionError(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: ActionErrorCode
    # Never contains the action's value: fill values can be passwords.
    message: str


class ActionResult(BaseModel):
    """What happened when one action ran. Agent-internal; the run log and the API build on it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    action: ActionType
    ok: bool
    started_at: datetime
    duration_ms: int
    bbox: BoundingBox | None = None
    """The resolved element in page coordinates (CSS px), measured just before acting. None without target."""
    scroll: ScrollOffset | None = None
    """Window scroll when the action ran: with a target, after scrolling it into view (the scroll the action
    itself uses); without one, after the action. `bbox - scroll` is the element's box on screen."""
    url_after: str
    """URL path after the action (no scheme or host), like `url_matches` in the contract."""
    strategy: LocatorStrategy | None = None
    """Which locator strategy found the target. None without target, or if nothing was found."""
    context: ElementContext | None = None
    """The dialog, menu, top bar or form section the target sits in, read before acting (for step text)."""
    element: Candidate | None = None
    """The resolved target as a healer sees it, read before acting: stored with the step as its fingerprint
    (#112). None without target, or if the page changed while reading it."""
    llm_attempts: list[LLMAttempt] = []
    """LLM requests made by the vision fallback (for the run log and the benchmark)."""
    candidates: list[Candidate] = []
    """After `target_not_found` / `ambiguous_target`: the visible elements with the planned role (#109)."""
    refilled: list[str] = []
    """Fields typed into earlier on this page that had lost their value and were typed again before this click
    (#330), described by role and name, never by value."""
    error: ActionError | None = None


class _InvalidActionError(Exception):
    pass


class _UnresolvedTargetError(Exception):
    def __init__(self, code: ActionErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: ActionErrorCode = code


class ActionExecutor:
    """Runs contract actions (click / fill / select / navigate / press / wait) on one page.

    The target is found by a fallback chain, one try per strategy
    (docs/research/phase-1-vishwas-agent-recovery.md): ARIA role + name → aria-label/<label> → visible
    text → CSS selector. Names match as substrings, so "Repository Name" finds "Repository Name *".
    A strategy counts only if it matches exactly ONE visible element. If role or text matched several,
    the optional vision locator picks the one Gemini points at. Vision never acts on an element that
    didn't match the planned role/name or text, and the action itself still goes through Playwright's
    actionability checks (no raw mouse clicks, no JS clicks).

    Failures come back as `ActionResult(ok=False)` with a typed error code; the executor never raises for a
    failed action. It does not decide whether an action is allowed: destructive actions must pass the
    policy layer before they reach `execute`.
    """

    def __init__(
        self, page: Page, vision: VisionLocator | None = None, *, settle_ms: int = 0, exact: bool = False
    ) -> None:
        self._page = page
        self._vision = vision
        self._exact = exact
        """Find a target only by its exact role and name (sketch guides, ADR 0015): the page was drawn from
        the steps, so a looser match could only find the wrong element."""
        self._settle_ms = settle_ms
        """Wait after a navigate: on GitHub a button clicked before the page's scripts have loaded does
        nothing ("New label" opened no dialog, #89)."""
        self.near: tuple[float, float, float, float] | None = None
        """Where a replayed step's element was when the workflow was recorded (x, y, width, height in page
        pixels). Among several same-named elements, a replay then picks the closest (#482: crates.io lists
        two "tokio" links). The caller sets it per step, never for a high-risk step."""
        self._option: str | None = None
        """The option a select action chooses, while its target is being found."""
        self._last_filled: Locator | None = None
        self._filled: list[tuple[Locator, str, str]] = []
        """(field, value, description) of every fill since the last navigate, for the check before a click.
        Values stay in memory only: they can be secrets."""
        """The field the last successful fill/select typed into: several identical buttons (Gitea's three
        "Update Settings") are told apart by which one belongs to that field's form (#83)."""

    async def execute(
        self,
        action: Action,
        target: Target | None = None,
        *,
        instruction: str | None = None,
        on_ready: Callable[[], Awaitable[None]] | None = None,
    ) -> ActionResult:
        """`instruction` (the step's instruction_text) helps the vision fallback tell candidates apart.

        `on_ready` runs once the target is found and scrolled into view, right before acting: the page as it
        looks when `bbox` and `scroll` are measured (the video's screenshot for a click, #388). Not called
        without a target."""
        started_at = datetime.now(UTC)
        t0 = time.perf_counter()
        bbox: BoundingBox | None = None
        scroll: ScrollOffset | None = None
        locator: Locator | None = None
        strategy: LocatorStrategy | None = None
        context: ElementContext | None = None
        element: Candidate | None = None
        attempts: list[LLMAttempt] = []
        candidates: list[Candidate] = []
        refilled: list[str] = []
        error: ActionError | None = None
        try:
            _validate(action, target)
            # A navigate goes to its URL: a target the model left on it (the link it meant to follow) is never
            # looked for. On Gitea that link was ambiguous, so the way around it failed the same way (#482).
            if action.type != "navigate" and target is not None and (target.role or target.selector):
                # A select's option names the dropdown when nothing else does (MusicBrainz, #482).
                self._option = action.value if action.type == "select" else None
                locator, strategy = await self._resolve(target, instruction, attempts)
                context = await element_context(locator)
                bbox, scroll = await self._page_bbox(locator)
                element = await self._describe(locator, target)
                if on_ready is not None:
                    await on_ready()
            if action.type == "click" and target is not None and target.role == "button":
                refilled = await self._refill_lost_values()
            await self._perform(action, locator)
            self._last_filled = locator if action.type in ("fill", "select") else self._last_filled
            if (
                action.type == "fill"
                and locator is not None
                and target is not None
                and action.value is not None
            ):
                self._filled.append((locator, action.value, _describe(target)))
            if action.type == "navigate":
                self._last_filled = None
                self._filled = []
            if locator is None:
                scroll = await self._scroll()
        except _InvalidActionError as e:
            error = ActionError(code="invalid_action", message=str(e))
        except _UnresolvedTargetError as e:
            error = ActionError(code=e.code, message=str(e))
            if e.code in ("target_not_found", "ambiguous_target") and target is not None and target.role:
                candidates = await role_candidates(self._page, target.role)
        except PlaywrightTimeoutError as e:
            error = ActionError(code="timeout", message=_first_line(e))
        except PlaywrightError as e:
            ambiguous = "strict mode violation" in str(e)
            code: ActionErrorCode = "ambiguous_target" if ambiguous else "action_failed"
            error = ActionError(code=code, message=_first_line(e))
        return ActionResult(
            action=action.type,
            ok=error is None,
            started_at=started_at,
            duration_ms=round((time.perf_counter() - t0) * 1000),
            bbox=bbox,
            scroll=scroll,
            url_after=self.current_path(),
            strategy=strategy,
            context=context,
            element=element,
            llm_attempts=attempts,
            candidates=candidates,
            refilled=refilled,
            error=error,
        )

    @staticmethod
    async def _describe(locator: Locator, target: Target) -> Candidate | None:
        try:
            return await describe_element(locator, target.role or "")
        except PlaywrightError:
            return None  # gone meanwhile: the action below reports it; the step just has no fingerprint

    async def _refill_lost_values(self) -> list[str]:
        """Before a button click: type again into any field filled on this page that lost its value.

        GitHub's new-issue form once wiped a typed title before "Create" while its scripts were still
        starting, although the fill had verified (#330). Fields that are gone, or can't report a value (rich
        editors), are skipped: the step's verification still decides whether the click worked."""
        refilled = []
        for field, value, what in self._filled:
            try:
                if await field.count() != 1 or await field.input_value(timeout=1_000) == value:
                    continue
                await field.fill(value)
                refilled.append(what)
            except PlaywrightError:
                continue
        return refilled

    def current_path(self) -> str:
        """The page's URL path (no scheme or host)."""
        return urlsplit(self._page.url).path or "/"

    def _strategies(self, target: Target) -> list[tuple[LocatorStrategy, Locator]]:
        page, name = self._page, target.name
        found: list[tuple[LocatorStrategy, Locator]] = []
        if self._exact:
            if target.role and name:
                found.append(("role", page.get_by_role(target.role, name=name, exact=True)))  # type: ignore[arg-type]
            return found
        if target.role:
            # Roles come from ARIA snapshots / the LLM as plain strings; Playwright checks them at runtime.
            found.append(("role", page.get_by_role(target.role, name=name)))  # type: ignore[arg-type]
            loose = _quote_insensitive(name) if name else None
            if loose is not None:
                # An LLM often drops or changes the quotes inside a name: "Create new branch from main" for
                # Gitea's button `Create new branch from "main"` (#83). Same words, anything in between.
                found.append(("role", page.get_by_role(target.role, name=loose)))  # type: ignore[arg-type]
            if name:
                found += [("label", page.get_by_label(name)), ("text", page.get_by_text(name))]
        if target.selector:
            found.append(("selector", page.locator(target.selector)))
        return found

    async def _resolve(
        self, target: Target, instruction: str | None, attempts: list[LLMAttempt]
    ) -> tuple[Locator, LocatorStrategy]:
        strategies = self._strategies(target)
        if not strategies:
            raise _UnresolvedTargetError("target_not_found", f"no way to find {_describe(target)}")
        # Wait (up to the action timeout) until ANY strategy shows something, then try them in order
        # without waiting again: a renamed element costs one timeout at most, not one per strategy.
        anything = strategies[0][1]
        for _, loc in strategies[1:]:
            anything = anything.or_(loc)
        if self._option and target.role in ("combobox", "listbox"):
            # A closed select's options aren't visible: wait for the dropdown that offers the option too.
            offering = self._page.locator("select").filter(
                has=self._page.locator("option", has_text=self._option)
            )
            anything = anything.or_(offering)
        try:
            await anything.filter(visible=True).first.wait_for(state="visible")
        except PlaywrightTimeoutError:
            hidden = any([await loc.count() > 0 for _, loc in strategies])
            code: ActionErrorCode = "timeout" if hidden else "target_not_found"
            raise _UnresolvedTargetError(code, f"no visible element for {_describe(target)}") from None
        if target.role not in _CONTROL_ROLES:  # an unnamed control is found by its text, below
            await self._wait_for_role(strategies)

        control = target.role in _CONTROL_ROLES
        several: list[Locator] = []
        for strategy, loc in strategies:
            if control and strategy == "text":
                # A control named by the text beside it (an unnamed checkbox in a to-do row): clicking that
                # text is not clicking the control (on Habitica it opened the edit dialog, #482). The control
                # nearest to the text is picked below instead.
                continue
            if several and strategy in ("label", "text"):
                # The role already matched several elements: the one meant is among them, not a lone text
                # match elsewhere. On Gitea a text "Issues" matched the whole repository header (#482).
                continue
            visible = loc.filter(visible=True)
            count = await visible.count()
            if count == 1:
                return visible, strategy
            if count > 1 and strategy == "role" and not several:
                # Several elements contain the name: one named exactly so is the one meant. Decided here,
                # before the weaker strategies: the label "Leave a comment" also contains "Comment" (#100).
                exact = await self._pick_exact_name(target)
                if exact is not None:
                    return exact, "role"
            if count > 1 and strategy in ("role", "text"):
                several.append(visible)
        if control and not several:
            near = await self._pick_near_text(target) or await self._pick_select_offering(target)
            if near is not None:
                return near, "near"
        if not several:
            raise _UnresolvedTargetError("target_not_found", f"no visible element for {_describe(target)}")
        in_form = await self._pick_in_filled_form(several)
        if in_form is not None:
            return in_form, "form"
        twin = await self._pick_twin_search(target)
        if twin is not None:
            return twin, "role"
        closest = await self._pick_closest(target, several)
        if closest is not None:
            return closest, "role"
        local = await self._pick_same_destination(several) or await self._pick_under_this_page(several)
        if local is not None:
            return local, "role"
        picked = await self._pick_with_vision(target, instruction, several, attempts)
        if picked is None:
            raise _UnresolvedTargetError(
                "ambiguous_target", f"several elements match {_describe(target)} and none could be picked"
            )
        return picked, "vision"

    @staticmethod
    async def _link_paths(group: Locator) -> list[str | None]:
        """Each element's link target (its own or its enclosing `<a>`'s), host to fragment; None if none."""
        try:
            hrefs: list[str | None] = await group.evaluate_all(
                "els => els.map(e => { const a = e.closest('a'); return a ? a.href : null; })"
            )
        except PlaywrightError:
            return []
        paths: list[str | None] = []
        for href in hrefs:
            if href is None:
                paths.append(None)
                continue
            parts = urlsplit(href)
            paths.append(f"{parts.netloc}{parts.path}?{parts.query}#{parts.fragment}")
        return paths

    async def _pick_same_destination(self, several: list[Locator]) -> Locator | None:
        """Same-named links that all go to the same place are one choice (#482): Gitea's dashboard lists
        "demo/bench-issues" in the feed and in the repository list. Following either is the step."""
        group = several[0]
        paths = await self._link_paths(group)
        if len(paths) > 1 and paths[0] is not None and all(p == paths[0] for p in paths):
            return group.first
        return None

    async def _pick_under_this_page(self, several: list[Locator]) -> Locator | None:
        """Of several same-named links, the only one leading inside the page Krama is on (#482). On a
        Codeberg or Gitea repository, "Issues" is both the site's own (/issues) and the repository's tab
        (/owner/repo/issues); the step means the repository's. Not on the home page, where every link is
        "inside"."""
        here = urlsplit(self._page.url).path.rstrip("/")
        if not here:
            return None
        group = several[0]
        try:
            hrefs: list[str | None] = await group.evaluate_all(
                "els => els.map(e => { const a = e.closest('a'); return a ? a.href : null; })"
            )
        except PlaywrightError:
            return None
        inside = [i for i, href in enumerate(hrefs) if href and urlsplit(href).path.startswith(here + "/")]
        return group.nth(inside[0]) if len(inside) == 1 else None

    @staticmethod
    async def _wait_for_role(strategies: list[tuple[LocatorStrategy, Locator]]) -> None:
        """Something matched, but only by label or text: give the element with the right role a moment
        (#482). On crates.io the heading "Search Results for 'tokio'" renders before the result links, so a
        replay clicked the heading's text instead of the link "tokio", and nothing happened. An element that
        really lost its role costs `_ROLE_GRACE_MS` once."""
        by_role = [loc for strategy, loc in strategies if strategy == "role"]
        if not by_role or len(by_role) == len(strategies):
            return
        role = by_role[0]
        for loc in by_role[1:]:
            role = role.or_(loc)
        role = role.filter(visible=True)
        if await role.count() > 0:
            return
        try:
            await role.first.wait_for(state="visible", timeout=_ROLE_GRACE_MS)
        except PlaywrightTimeoutError:
            return

    async def _pick_closest(self, target: Target, several: list[Locator]) -> Locator | None:
        """With `near` set (a replay): the same-named element whose centre is closest to where the recorded
        one was. Exactly-named ones first, else the role matches. Deterministic and free, so before vision."""
        if self.near is None:
            return None
        group = several[0]
        if target.role and target.name:
            exact = self._page.get_by_role(target.role, name=target.name, exact=True).filter(visible=True)  # type: ignore[arg-type]
            if await exact.count() > 1:
                group = exact
        x, y, w, h = self.near
        cx, cy = x + w / 2, y + h / 2
        scroll = await self._scroll()  # bounding_box() is in the viewport; `near` is in page pixels
        best: tuple[float, int] | None = None
        for i in range(min(await group.count(), 20)):
            box = await group.nth(i).bounding_box()
            if box is None:
                continue
            bx = box["x"] + scroll.x + box["width"] / 2
            by = box["y"] + scroll.y + box["height"] / 2
            d = (bx - cx) ** 2 + (by - cy) ** 2
            if best is None or d < best[0]:
                best = (d, i)
        return group.nth(best[1]) if best is not None else None

    async def _pick_near_text(self, target: Target) -> Locator | None:
        """A control without that name, nearest to the visible text `target.name` (#482): unnamed checkboxes
        on Habitica and the-internet, MusicBrainz's unnamed search-type select. Same row first: vertical
        distance counts three times the horizontal gap. None when no text matches, no control is close
        (`_NEAR_PX`), or two are equally close: the step then fails as before instead of guessing."""
        if not target.role or not target.name:
            return None
        texts: list[list[float]] = await self._page.evaluate(_TEXT_BOXES, target.name)
        if not texts:
            return None
        controls = self._page.get_by_role(target.role).filter(visible=True)  # type: ignore[arg-type]
        scroll = await self._scroll()
        scored: list[tuple[float, int]] = []
        for i in range(min(await controls.count(), 50)):
            box = await controls.nth(i).bounding_box()
            if box is None:
                continue
            cx, cy = box["x"] + scroll.x + box["width"] / 2, box["y"] + scroll.y + box["height"] / 2
            best = min(_near_score(cx, cy, box["width"], t) for t in texts)
            scored.append((best, i))
        scored.sort()
        if not scored or scored[0][0] > _NEAR_PX:
            return None
        if len(scored) > 1 and scored[1][0] - scored[0][0] < 4:
            return None  # two controls equally close: don't guess
        return controls.nth(scored[0][1])

    async def _pick_select_offering(self, target: Target) -> Locator | None:
        """For a select action: the one visible dropdown that offers the option being chosen, when no dropdown
        has the target's name (MusicBrainz's search type has no label at all, #482). None if none or several
        offer it."""
        if target.role not in ("combobox", "listbox") or not self._option:
            return None
        offering = self._page.locator("select").filter(
            has=self._page.locator("option", has_text=self._option), visible=True
        )
        return offering if await offering.count() == 1 else None

    async def _pick_twin_search(self, target: Target) -> Locator | None:
        """The first of several visible search boxes with exactly the same name. They do the same thing: the
        Python docs show "Quick search" in the header and in the sidebar at 1280 px, and without vision the
        step failed as ambiguous (Phase 7, #470). Only search boxes: two same-named buttons or fields can
        differ."""
        if target.role != "searchbox" or not target.name:
            return None
        twins = self._page.get_by_role("searchbox", name=target.name, exact=True).filter(visible=True)
        return twins.first if await twins.count() > 1 else None

    async def _pick_exact_name(self, target: Target) -> Locator | None:
        """The one visible element whose name is exactly the target's, when the substring match found several.
        Names match as substrings, so "Comment" also finds "Close with Comment"; both sit in the comment form,
        and the vision fallback once clicked the sidebar instead (#100)."""
        if not target.role or not target.name:
            return None
        exact = self._page.get_by_role(target.role, name=target.name, exact=True).filter(visible=True)  # type: ignore[arg-type]
        return exact if await exact.count() == 1 else None

    async def _pick_in_filled_form(self, several: list[Locator]) -> Locator | None:
        """The one candidate inside the form of the field filled just before, or None. Deterministic and free,
        so it goes before the vision fallback: "fill a field, then submit its form" is the usual flow."""
        if self._last_filled is None:
            return None
        try:
            form = await self._last_filled.evaluate_handle("e => e.closest('form')")
            if await form.evaluate("f => f === null"):
                return None
            for candidates in several:  # role matches first, then text matches
                hits = [
                    candidates.nth(i)
                    for i in range(await candidates.count())
                    if await candidates.nth(i).evaluate("(e, f) => f.contains(e)", form)
                ]
                if len(hits) == 1:
                    return hits[0]
        except PlaywrightError:
            return None  # the field is gone (another page): no form to go by
        return None

    async def _pick_with_vision(
        self, target: Target, instruction: str | None, several: list[Locator], attempts: list[LLMAttempt]
    ) -> Locator | None:
        """The one candidate whose box contains the point Gemini chose, or None."""
        if self._vision is None:
            return None
        result = await self._vision.point(self._page, target, instruction)
        attempts += result.attempts
        if result.point is None:
            return None
        x, y = result.point
        for candidates in several:  # role matches first, then text matches
            hits = []
            for i in range(await candidates.count()):
                box = await candidates.nth(i).bounding_box()  # viewport coordinates, like the screenshot
                if box and _contains(box, x, y):
                    hits.append(candidates.nth(i))
            if len(hits) == 1:
                return hits[0]
        return None

    async def _perform(self, action: Action, locator: Locator | None) -> None:
        value = action.value
        match action.type:
            case "click":
                assert locator is not None
                await locator.click()
            case "fill":
                assert locator is not None and value is not None
                await locator.fill(value)
            case "select":
                assert locator is not None and value is not None
                await locator.select_option(value)
            case "navigate":
                assert value is not None
                await self._page.goto(value, wait_until="domcontentloaded")
                if self._settle_ms:
                    await self._page.wait_for_timeout(self._settle_ms)
            case "press":
                assert value is not None
                if locator is not None:
                    await locator.press(value)
                else:
                    await self._page.keyboard.press(value)
            case "wait":
                # With a target, waiting for it to be visible already happened above.
                if locator is None:
                    await self._page.wait_for_load_state("domcontentloaded")

    async def _page_bbox(self, locator: Locator) -> tuple[BoundingBox | None, ScrollOffset]:
        # The action scrolls the element into view before acting. Doing it first means the scroll measured
        # here is the one the action (and the recording) happens at (phase-2-vishwas-coordinates.md).
        await locator.scroll_into_view_if_needed()
        box = await locator.bounding_box()
        scroll = await self._scroll()
        if box is None:
            return None, scroll
        # bounding_box() is relative to the viewport; the contract wants page coordinates.
        return (box["x"] + scroll.x, box["y"] + scroll.y, box["width"], box["height"]), scroll

    async def _scroll(self) -> ScrollOffset:
        x, y = await self._page.evaluate("[window.scrollX, window.scrollY]")
        return ScrollOffset(x=max(x, 0), y=max(y, 0))


def _validate(action: Action, target: Target | None) -> None:
    has_target = target is not None and bool(target.role or target.selector)
    if target is not None and target.name and not (target.role or target.selector):
        raise _InvalidActionError("target has a name but no role or selector")
    if action.type in _NEEDS_TARGET and not has_target:
        raise _InvalidActionError(f"{action.type} needs a target with a role or a selector")
    if action.type in _NEEDS_VALUE and action.value is None:
        raise _InvalidActionError(f"{action.type} needs a value")
    if action.type == "navigate" and not (action.value or "").startswith("/"):
        # Only paths on the site under test; a full URL could leave it.
        raise _InvalidActionError("navigate takes a URL path starting with '/', not a full URL")
    if action.type == "navigate" and (action.value or "").startswith("//"):
        raise _InvalidActionError("navigate takes a URL path, not a protocol-relative URL")


def _quote_insensitive(name: str) -> re.Pattern[str] | None:
    """The name's words in order, with anything but letters and digits between them (quotes, typographic
    quotes, punctuation), case-insensitive. No literal quote characters: Playwright puts the regex into a
    selector string, and a quote inside it breaks that selector."""
    words = re.findall(r"\w+", name)
    if not words:
        return None
    return re.compile(r"\W*" + r"\W+".join(re.escape(w) for w in words), re.IGNORECASE)


def _contains(box: FloatRect, x: float, y: float) -> bool:
    return box["x"] <= x <= box["x"] + box["width"] and box["y"] <= y <= box["y"] + box["height"]


def _describe(target: Target) -> str:
    parts = [f"role={target.role}" if target.role else "", f"name={target.name!r}" if target.name else ""]
    parts.append(f"selector={target.selector!r}" if target.selector else "")
    return " ".join(p for p in parts if p)


def _first_line(e: Exception) -> str:
    return str(e).strip().splitlines()[0][:300] if str(e).strip() else type(e).__name__


_CONTROL_ROLES = frozenset(
    {"checkbox", "radio", "switch", "combobox", "listbox", "textbox", "searchbox", "spinbutton", "slider"}
)
"""Roles a step may name by the text beside them when they have no name of their own."""

_NEAR_PX = 300.0
_ROLE_GRACE_MS = 3_000
"""How long a label or text match waits for an element with the target's role to render (#482)."""
"""How far (weighted, page pixels) a control may be from its text to count as the one meant."""

# Boxes (page pixels) of the visible text nodes that say the name: exactly first, else containing it.
_TEXT_BOXES = """(name) => {
  const want = name.trim().toLowerCase(), exact = [], partial = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walk.nextNode(); node && exact.length + partial.length < 40; node = walk.nextNode()) {
    const text = (node.textContent || "").trim().toLowerCase();
    if (!text || !text.includes(want)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const r = range.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    (text === want ? exact : partial).push([r.x + scrollX, r.y + scrollY, r.width, r.height]);
  }
  return exact.length ? exact : partial;
}"""


def _near_score(cx: float, cy: float, width: float, text: list[float]) -> float:
    """Distance from a control's centre to a text box: the vertical gap weighs three times the horizontal one,
    so the control in the same row wins over one straight above or below."""
    x, y, w, h = text
    dy = abs(cy - (y + h / 2))
    gap = max(x - (cx + width / 2), cx - width / 2 - (x + w), 0.0)
    return dy * 3 + gap
