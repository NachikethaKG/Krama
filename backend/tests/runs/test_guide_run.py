"""Sketch-guide runs (ADR 0015) end to end: real Postgres, Chromium, observer and verifier; fake search, page
reader and LLM. The guide is made, its steps recorded on the drawn screens, and the workflow stored as a
sketch."""

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts_gen.guide_schema import GuideRequest
from app.db import GuideRow, PlanRow, RunRow, TaskRow, WorkflowRow
from app.guides.maker import GuideMaker
from app.guides.search import FakeGuideSearch, SearchResult
from app.guides.sketch import ORIGIN
from app.llm.fake import FakeProvider, FakeResponse
from app.runs import InProcessExecutor, RunStore
from app.runs.do_it import workflow_inputs
from app.runs.inputs import DoItRefusedError
from app.runs.reverify import ReverifyRefusedError, create_reverify_run
from tests.guides.conftest import draft_json
from tests.guides.test_maker import OFFICIAL, FakeReader
from tests.runs.test_executor import environment, events, run_row, run_to_end

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("stop_runs")]

Sessions = async_sessionmaker[AsyncSession]
REQUEST = GuideRequest(
    device_kind="computer", brand="Microsoft", version="Windows 11", task="Change the default printer"
)


async def guide_run(sessions: Sessions, request: GuideRequest = REQUEST) -> UUID:
    async with sessions.begin() as s:
        task = TaskRow(prompt=request.task, target_url=ORIGIN + "/", status="planned")
        s.add(task)
        await s.flush()
        plan = PlanRow(task_id=task.id, status="approved", risk="low", expected_result=request.task, steps=[])
        s.add(plan)
        await s.flush()
        run = RunRow(plan_id=plan.id, plan_revision=1, status="queued", kind="guide")
        s.add(run)
        await s.flush()
        s.add(GuideRow(run_id=run.id, request=request.model_dump(mode="json")))
        return run.id


def maker(draft: dict[str, Any] | None = None, *urls: str) -> GuideMaker:
    llm = FakeProvider([FakeResponse(name="d", schema_name="GuideDraft", response=draft or draft_json())])
    search = FakeGuideSearch([SearchResult(url=u, title="") for u in (urls or (OFFICIAL,))])
    return GuideMaker(search, FakeReader(), llm)


async def guide_row(sessions: Sessions, run_id: UUID) -> GuideRow:
    async with sessions() as s:
        row = await s.scalar(select(GuideRow).where(GuideRow.run_id == run_id))
        assert row is not None
        return row


async def test_a_guide_run_records_its_steps_on_the_sketch(sessions: Sessions, tmp_path: Path) -> None:
    run_id = await guide_run(sessions)
    executor = InProcessExecutor(RunStore(sessions), environment(tmp_path, guides=maker()))
    await run_to_end(executor, run_id)

    run = await run_row(sessions, run_id)
    assert run.status == "verified", run.error
    payloads = await events(sessions, run_id)
    assert payloads[0]["type"] == "run.started" and payloads[0]["total_steps"] == 6
    assert sum(p["type"] == "step.verified" for p in payloads) == 6
    async with sessions() as s:
        workflow = await s.scalar(select(WorkflowRow).where(WorkflowRow.run_id == run_id))
        assert workflow is not None
        steps = list(workflow.steps)
        plan = await s.get(PlanRow, run.plan_id)
    assert workflow.kind == "sketch" and workflow.status == "verified"
    assert workflow.confidence_level == "high" and workflow.target_app == "Microsoft"
    assert workflow.sources == [{"url": OFFICIAL, "title": "Change your default printer in Windows"}]
    assert workflow.title == "Change the default printer in Windows 11"
    assert workflow.recording_path is not None
    assert [st.sketch for st in steps] == [True] * 6
    assert steps[0].instruction_text == "Open Settings from the Start menu."  # the guide's words, kept
    assert all(st.verification["result"] == "verified" for st in steps)
    assert plan is not None and len(plan.steps) == 6
    guide = await guide_row(sessions, run_id)
    assert guide.source == {"url": OFFICIAL, "title": "Change your default printer in Windows"}
    assert guide.confidence_level == "high" and guide.llm_calls == 1
    assert guide.screens is not None and set(guide.screens) == {"/s1", "/s2", "/s3", "/s4", "/s5"}

    # Never replayed, re-verified or run for the user: it was drawn, not recorded on the real site.
    with pytest.raises(ReverifyRefusedError) as refused:
        await create_reverify_run(sessions, workflow.id, None)
    assert refused.value.reason == "sketch_guide"
    async with sessions() as s:
        row = await s.get(WorkflowRow, workflow.id)
        assert row is not None
        with pytest.raises(DoItRefusedError) as no_do_it:
            await workflow_inputs(s, row, None)
    assert no_do_it.value.reason == "sketch_guide"


async def test_no_sketch_fails_with_the_text_answer(sessions: Sessions, tmp_path: Path) -> None:
    broken = draft_json()
    broken["steps"][1]["target"] = "Nowhere"
    run_id = await guide_run(sessions)
    executor = InProcessExecutor(RunStore(sessions), environment(tmp_path, guides=maker(broken)))
    await run_to_end(executor, run_id)

    run = await run_row(sessions, run_id)
    assert run.status == "failed" and run.error is not None
    details = run.error["details"]
    assert details["reason"] == "no_sketch" and details["why"] == "draft_unusable"
    assert details["sources"] == [{"url": OFFICIAL, "title": "Change your default printer in Windows"}]
    assert "1. Open Settings from the Start menu." in details["answer"]
    assert [p["type"] for p in await events(sessions, run_id)] == ["run.failed"]
    guide = await guide_row(sessions, run_id)
    assert guide.answer == details["answer"] and guide.llm_calls == 2
    async with sessions() as s:
        assert await s.scalar(select(WorkflowRow).where(WorkflowRow.run_id == run_id)) is None


async def test_without_guides_a_guide_run_fails(sessions: Sessions, tmp_path: Path) -> None:
    run_id = await guide_run(sessions)
    await run_to_end(InProcessExecutor(RunStore(sessions), environment(tmp_path)), run_id)
    run = await run_row(sessions, run_id)
    assert run.status == "failed" and run.error is not None
    assert run.error["details"]["reason"] == "guides_unavailable"
