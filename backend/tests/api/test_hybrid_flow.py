"""Hybrid guides (ADR 0015 §7, #533) end to end: a task run pauses at the test site's sign-in wall, its owner
continues without signing in, and the rest is drawn as a sketch in the same run and recording. Real Postgres,
Chromium, observer, verifier and policy; fake planner LLM, search, page reader and draft LLM."""

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.api.services import Services
from app.db import GuideRow, WorkflowRow
from app.guides.maker import GuideMaker
from app.guides.search import FakeGuideSearch, SearchResult
from app.llm.fake import FakeProvider, FakeResponse
from app.policy import PolicyService
from tests.api.test_flow import Api, Sessions, reply, services
from tests.api.test_takeover_flow import WALL_PLAN, start, wait_status
from tests.guides.conftest import draft_json
from tests.guides.test_maker import FakeReader

pytestmark = pytest.mark.anyio

HELP = "https://127.0.0.1/help/new-item"
"""The test site's own help page (its own domain counts as official for a hybrid)."""


def maker(*urls: str) -> GuideMaker:
    llm = FakeProvider([FakeResponse(name="d", schema_name="GuideDraft", response=draft_json())])
    search = FakeGuideSearch([SearchResult(url=u, title="") for u in urls])
    return GuideMaker(search, FakeReader(), llm)


def hybrid_services(sessions: Sessions, tmp_path: Path, guides: GuideMaker | None) -> Services:
    svc = services(sessions, tmp_path, reply(WALL_PLAN), policy=PolicyService(), guides=guides)
    svc.guides = guides is not None
    return svc


async def paused_at_wall(api: Api, site: str) -> tuple[UUID, dict[str, Any]]:
    run_id = await start(api, site)
    paused = await wait_status(api, run_id, "paused")
    assert paused.current_seq == 2
    return run_id, paused.model_dump()


async def test_continuing_without_signing_in_makes_a_hybrid_guide(
    sessions: Sessions, tmp_path: Path, site: str
) -> None:
    async with Api(hybrid_services(sessions, tmp_path, maker(HELP))) as api:
        run_id, _ = await paused_at_wall(api, site)
        sketched = await api.client.post(f"/runs/{run_id}/sketch", json={"step_seq": 2})
        assert sketched.status_code == 202, sketched.text
        done = await wait_status(api, run_id, "verified")
        stream = await api.events(run_id)

    types = [e["type"] for e in stream]
    pause = stream[types.index("run.paused")]
    assert (pause["reason"], pause["sketch_available"]) == ("auth_wall", True)
    sketching = stream[types.index("run.sketching")]
    assert sketching["step_seq"] == 2 and sketching["total_steps"] == 8
    assert sketching["source"]["url"] == HELP
    hand_over = [e for e in stream if e["type"] == "step.verified" and e["step_seq"] == 2]
    assert hand_over and hand_over[0]["performed_by"] == "human"

    async with sessions() as s:
        workflow = await s.scalar(select(WorkflowRow).where(WorkflowRow.run_id == run_id))
        assert workflow is not None
        steps = sorted(workflow.steps, key=lambda st: st.seq)
        guide = await s.scalar(select(GuideRow).where(GuideRow.run_id == run_id))
    assert done.workflow_id == workflow.id
    assert workflow.kind == "hybrid" and workflow.confidence_level == "high"
    assert workflow.sources == [{"url": HELP, "title": "Change your default printer in Windows"}]
    assert [st.seq for st in steps] == list(range(1, 9))
    # Step 1 ran on the real site; step 2 is the owner's own sign-in; steps 3-8 ran on the drawn screens.
    assert (steps[0].sketch, steps[0].performed_by) == (False, "krama")
    assert (steps[1].sketch, steps[1].performed_by) == (False, "human")
    assert steps[1].instruction_text.startswith("Sign in to 127.0.0.1 yourself")
    assert "?" not in steps[1].observed_state["url"]
    assert all(st.sketch and st.performed_by == "krama" for st in steps[2:])
    assert guide is not None and guide.request["device_kind"] == "website" and guide.llm_calls == 1


async def test_no_sketch_fails_the_run_with_the_answer(sessions: Sessions, tmp_path: Path, site: str) -> None:
    # The only search result is a forum: nothing official to draw from.
    async with Api(hybrid_services(sessions, tmp_path, maker("https://forum.example.org/t/1"))) as api:
        run_id, _ = await paused_at_wall(api, site)
        assert (await api.client.post(f"/runs/{run_id}/sketch", json={"step_seq": 2})).status_code == 202
        failed = await wait_status(api, run_id, "failed")

    assert failed.error is not None and failed.error.details is not None
    details = failed.error.details
    assert (details["reason"], details["why"]) == ("no_sketch", "no_official_page")
    assert details["step_seq"] == 2


async def test_sketch_is_refused_when_off_or_not_at_a_wall(
    sessions: Sessions, tmp_path: Path, site: str
) -> None:
    # Guides off: the pause doesn't offer a sketch, and asking for one is a 503.
    async with Api(hybrid_services(sessions, tmp_path, None)) as api:
        run_id, _ = await paused_at_wall(api, site)
        off = await api.client.post(f"/runs/{run_id}/sketch", json={"step_seq": 2})
        assert off.status_code == 503 and off.json()["error"]["code"] == "llm_unavailable"
        pause = await api.svc.store.last_pause(run_id)
        assert pause is not None and pause["reason"] == "auth_wall" and not pause["sketch_available"]
        await api.client.post(f"/runs/{run_id}/cancel")

    # Guides on, but the wrong step: 409, and the run stays paused.
    async with Api(hybrid_services(sessions, tmp_path, maker(HELP))) as api:
        run_id, _ = await paused_at_wall(api, site)
        wrong = await api.client.post(f"/runs/{run_id}/sketch", json={"step_seq": 1})
        assert wrong.status_code == 409, wrong.text
        assert (await wait_status(api, run_id, "paused")).current_seq == 2
        await api.client.post(f"/runs/{run_id}/cancel")
