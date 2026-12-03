"""POST /guides: a sketch guide for a device or program Krama's browser can't open (ADR 0015).

The request is checked like a site (ADR 0012): banking, payments, government identity and health tasks are
refused before any search. Then a guide run is queued with an approved, empty plan: the run finds the
official page, drafts the steps, draws the screens and records them (`app.runs.executor`). Poll the run, or
watch it on the live view, like any run; a finished one names its workflow, a sketch.
"""

from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.auth import CurrentUser
from app.api.convert import run_out
from app.api.errors import ApiException
from app.api.services import ServicesDep
from app.contracts_gen.common_schema import ErrorResponse
from app.contracts_gen.guide_schema import GuideRequest
from app.contracts_gen.run_schema import Run
from app.db import GuideRow, PlanRow, RunRow, TaskRow
from app.guides.sketch import ORIGIN
from app.policy.sites import guide_refusal

router = APIRouter(tags=["guides"])


def guide_prompt(request: GuideRequest) -> str:
    """The task's prompt: what the guide is for, as the user would say it."""
    device = " ".join(p for p in (request.brand, request.model) if p)
    return f"{request.task} ({device})"


@router.post(
    "/guides",
    status_code=202,
    responses={
        422: {"model": ErrorResponse, "description": "A banking, payment, identity or health task"},
        503: {"model": ErrorResponse, "description": "Sketch guides are off on this server (no Groq key)"},
    },
)
async def create_guide(body: GuideRequest, user: CurrentUser, services: ServicesDep) -> Run:
    """Queue a sketch-guide run. It fails with reason `no_sketch` and a text answer (with the source when
    one was found) if no followable sketch can be made."""
    message = guide_refusal(body.brand, body.model, body.task)
    if message is not None:
        raise ApiException(422, "validation_error", message, {"reason": "sensitive_site"})
    if not services.guides:
        raise ApiException(503, "llm_unavailable", "Sketch guides are off: the server has no GROQ_API_KEY")
    async with services.sessions.begin() as s:
        task = TaskRow(user_id=user.id, prompt=guide_prompt(body), target_url=ORIGIN + "/", status="planned")
        s.add(task)
        await s.flush()
        plan = PlanRow(
            task_id=task.id,
            status="approved",
            risk="low",
            expected_result=body.task,
            steps=[],
            approved_at=datetime.now(UTC),  # asking for the guide is the approval: its steps act on a sketch
        )
        s.add(plan)
        await s.flush()
        run = RunRow(plan_id=plan.id, plan_revision=1, status="queued", kind="guide")
        s.add(run)
        await s.flush()
        s.add(GuideRow(user_id=user.id, run_id=run.id, request=body.model_dump(mode="json")))
        await s.flush()
        out = run_out(run, None)
    await services.executor.submit(run.id)
    return out
