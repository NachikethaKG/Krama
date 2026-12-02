"""POST /guides (ADR 0015) end to end: the API queues a guide run, the executor makes and records the sketch
(fake search, reader and LLM; real Postgres and Chromium), and the stored workflow says it is a sketch."""

from pathlib import Path

import pytest

from app.api.services import Services
from app.contracts_gen.run_schema import Run
from app.contracts_gen.workflow_schema import Workflow
from tests.api.test_flow import Api, Sessions, services
from tests.guides.test_maker import OFFICIAL
from tests.runs.test_guide_run import maker

pytestmark = pytest.mark.anyio

BODY = {
    "device_kind": "computer",
    "brand": "Microsoft",
    "version": "Windows 11",
    "task": "Change the default printer",
}


def guide_services(sessions: Sessions, tmp_path: Path, *, on: bool = True) -> Services:
    svc = services(sessions, tmp_path, guides=maker())
    svc.guides = on
    return svc


async def test_a_guide_becomes_a_sketch_workflow(sessions: Sessions, tmp_path: Path) -> None:
    async with Api(guide_services(sessions, tmp_path)) as api:
        created = await api.client.post("/guides", json=BODY)
        assert created.status_code == 202, created.text
        run = Run.model_validate(created.json())
        assert run.kind == "guide" and run.status == "queued"
        stream = await api.events(run.id)
        assert stream[-1]["type"] == "run.completed", stream[-1]
        workflow = Workflow.model_validate(
            (await api.client.get(f"/workflows/{stream[-1]['workflow_id']}")).json()
        )
        assert workflow.kind == "sketch" and workflow.confidence_level == "high"
        assert [str(s.url) for s in workflow.sources or []] == [OFFICIAL]
        assert all(step.sketch for step in workflow.steps)

        summaries = (await api.client.get("/workflows")).json()["items"]
        assert [(w["kind"], w["confidence_level"]) for w in summaries] == [("sketch", "high")]

        text = (await api.client.get(f"/workflows/{workflow.id}/guide.md")).text
        assert "Verified" not in text and "Sketch guide · based on" in text

        for path in ("reverify", "regenerate"):
            refused = await api.client.post(f"/workflows/{workflow.id}/{path}")
            assert refused.status_code == 409, (path, refused.text)
            assert refused.json()["error"]["details"]["reason"] == "sketch_guide"


@pytest.mark.parametrize(
    "body",
    [
        {**BODY, "brand": "PayPal", "task": "Send money to a friend"},
        {**BODY, "brand": "Samsung", "device_kind": "phone", "task": "Share my Samsung Health data"},
    ],
)
async def test_sensitive_guides_are_refused_before_any_search(
    sessions: Sessions, tmp_path: Path, body: dict[str, str]
) -> None:
    async with Api(guide_services(sessions, tmp_path)) as api:
        refused = await api.client.post("/guides", json=body)
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["details"]["reason"] == "sensitive_site"


async def test_guides_are_off_without_a_groq_key(sessions: Sessions, tmp_path: Path) -> None:
    async with Api(guide_services(sessions, tmp_path, on=False)) as api:
        off = await api.client.post("/guides", json=BODY)
        assert off.status_code == 503 and off.json()["error"]["code"] == "llm_unavailable"


async def test_a_bad_request_is_a_validation_error(sessions: Sessions, tmp_path: Path) -> None:
    async with Api(guide_services(sessions, tmp_path)) as api:
        bad = await api.client.post("/guides", json={**BODY, "device_kind": "fridge"})
        assert bad.status_code == 422
