"""Sketch-guide benchmark for the Phase 8 exit gate (#534, ADR 0015): Krama's guides on 4 kinds of task.

Each task takes the product path:

- tv, phone, computer: POST /guides with the request (the "A device or app" form), then follow the run.
- hybrid: POST /tasks on the web app's public site and approve the outline, without signing in. The run must
  pause at the sign-in wall with the sketch offer; the runner goes on as a sketch (POST /runs/{id}/sketch).

For each guide it records what the gate checks (docs/research/phase-8-decisions-alignment.md §2.6):

- E1: the outcome (a guide, or `no_sketch` with a text answer), the source page, the confidence label and the
  steps, for the review against the source page (`gate.md` lists them);
- E3: the workflow's `kind` (never `verified`), every step's `sketch` flag, and whether reverify and
  "do it for me" refuse it;
- E4: the guide's own LLM calls (`guides.llm_calls`) and the tokens of every LLM call during the task.

Run from the repo root, with the API on :8000 and the same environment (`LLM_PROVIDER=groq`, GROQ_API_KEY):

    uv run --project backend python -m benchmarks.guide_gate [--only NAME ...] [--fresh]
        [--out benchmarks/results/guides]

It resumes from `gate.json` and skips tasks that have a verdict; `--only NAME` runs a task again.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from benchmarks.api_runner import FINAL, ApiAgentRunner
from benchmarks.real_sites import _db, events_of, origin_of, provider_models, trouble_of

TASKS_FILE = Path(__file__).resolve().parent / "tasks" / "guides" / "gate.yaml"
KINDS = ("tv", "phone", "computer", "hybrid")


@dataclass(frozen=True)
class GuideTask:
    name: str
    kind: str
    request: dict[str, str] = field(default_factory=dict)
    """tv, phone, computer: the `GuideRequest`."""
    target: str = ""
    prompt: str = ""
    """hybrid: the web app's public site and the task."""


@dataclass
class GuideResult:
    name: str
    kind: str
    outcome: str = "not_run"
    """sketch, hybrid, no_sketch, failed, paused (not at a sign-in wall, or no sketch offer), planning_<x>,
    signed_in (the owner has a saved sign-in for the hybrid's site), error; `quota` or `llm_down` when the
    provider refused or was overloaded and the task got no guide: no verdict, it runs again."""
    why: str | None = None
    seconds: float = 0.0
    guide_llm_calls: int | None = None
    """The guide's own calls (search, draft, repairs): E4."""
    llm_calls: int = 0
    tokens: int = 0
    """Every LLM call during the task, with a hybrid's planning and steps before the wall."""
    source: dict[str, str] | None = None
    confidence: str | None = None
    answer: str | None = None
    """no_sketch: the text answer given instead."""
    workflow_id: str | None = None
    workflow_kind: str | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    """seq, instruction, sketch, performed_by."""
    reverify: str | None = None
    do_it: str | None = None
    """The refusal's reason (`sketch_guide`), or `allowed` (a separation failure)."""

    @property
    def guided(self) -> bool:
        """E1: a guide, or the text answer instead (a correct refusal when the review agrees)."""
        return self.outcome in ("sketch", "hybrid", "no_sketch")

    @property
    def separated(self) -> bool | None:
        """E3: never verified, its steps flagged, and reverify and do-it refuse it. None without a guide."""
        if self.workflow_id is None:
            return None
        flags_ok = (
            all(s["sketch"] for s in self.steps)
            if self.kind != "hybrid"
            else (any(s["sketch"] for s in self.steps) and not self.steps[0]["sketch"])
        )
        return (
            self.workflow_kind not in (None, "verified")
            and flags_ok
            and self.reverify not in (None, "allowed")
            and self.do_it not in (None, "allowed")
        )


def load_tasks(path: Path = TASKS_FILE) -> list[GuideTask]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [GuideTask(**t) for t in data.get("tasks", [])]


class GuideRunner:
    def __init__(self, api_url: str = "http://127.0.0.1:8000/api/v1", *, timeout: float = 600.0) -> None:
        self.api = ApiAgentRunner(target_url="", api_url=api_url, timeout=timeout, poll_s=2.0)
        self.timeout = timeout
        self.models: list[str] | None = None

    def run(self, task: GuideTask) -> GuideResult:
        result = GuideResult(task.name, task.kind)
        t0 = time.time()
        started = datetime.now(UTC)
        try:
            self.api._sign_in()
            run_id = self._hybrid(task, result) if task.kind == "hybrid" else self._guide(task)
            if run_id is not None:
                self._finish(run_id, result)
        except Exception as e:  # one broken task must not stop the gate
            result.outcome, result.why = "error", f"{type(e).__name__}: {e}"[:300]
        result.seconds = round(time.time() - t0, 1)
        calls, tokens, trouble = usage(started, datetime.now(UTC), self.models)
        result.llm_calls, result.tokens = calls, tokens
        if trouble is not None and not result.guided and "LLM" in (result.why or "") + result.outcome:
            result.why, result.outcome = f"{result.outcome}: {result.why or ''}"[:300], trouble
        return result

    def _guide(self, task: GuideTask) -> str:
        run: dict[str, Any] = self.api._call("POST", "/guides", task.request)
        return str(run["id"])

    def _hybrid(self, task: GuideTask, result: GuideResult) -> str | None:
        """Up to the sign-in wall on the real site, then on as a sketch. None if it never got there."""
        api = self.api
        profiles = api._call("GET", "/sites/profiles").get("items", [])
        if any(p.get("site") == origin_of(task.target) for p in profiles):
            result.outcome = "signed_in"
            result.why = f"remove the saved sign-in for {origin_of(task.target)} on /sites first"
            return None
        created = api._call("POST", "/tasks", {"prompt": task.prompt, "target_url": task.target})
        planned = api._wait(
            f"/tasks/{created['id']}", lambda t: t["status"] != "planning", time.perf_counter()
        )
        if planned["status"] != "planned":
            result.outcome = f"planning_{planned['status']}"
            result.why = planned.get("clarification_question") or json.dumps(planned.get("error"))[:300]
            return None
        plan = api._call("GET", f"/plans/{planned['plan_id']}")
        run = api._call("POST", f"/plans/{plan['id']}/approve", {"revision": plan["revision"]})
        run_id = str(run["id"])
        run = self._wait_run(run_id, stop_at_pause=True)
        if run["status"] != "paused":
            result.outcome = "failed" if run["status"] in FINAL else "error"
            result.why = (
                f"ended {run['status']} before a sign-in wall: {(run.get('error') or {}).get('message')}"
            )
            return None
        pause = _last(events_of(run_id), "run.paused")
        if pause.get("reason") != "auth_wall" or not pause.get("sketch_available"):
            api._call("POST", f"/runs/{run_id}/cancel")
            result.outcome = "paused"
            result.why = f"paused for {pause.get('reason')} (sketch offered: {pause.get('sketch_available')})"
            return None
        api._call("POST", f"/runs/{run_id}/sketch", {"step_seq": pause.get("step_seq", 1)})
        return run_id

    def _wait_run(self, run_id: str, *, stop_at_pause: bool = False) -> dict[str, Any]:
        deadline = time.perf_counter() + self.timeout
        while time.perf_counter() < deadline:
            run = self.api._call("GET", f"/runs/{run_id}")
            if run["status"] in FINAL or (stop_at_pause and run["status"] == "paused"):
                return run
            time.sleep(2)
        self.api._call("POST", f"/runs/{run_id}/cancel")
        raise TimeoutError(f"run {run_id} not done after {self.timeout:g} s")

    def _finish(self, run_id: str, result: GuideResult) -> None:
        run = self._wait_run(run_id)
        guide = guide_row(run_id)
        if guide is not None:
            result.source, result.confidence = guide["source"], guide["confidence_level"]
            result.guide_llm_calls, result.answer = guide["llm_calls"], guide["answer"]
        error = run.get("error") or {}
        if run["status"] != "verified":
            reason = (error.get("details") or {}).get("reason")
            result.outcome = "no_sketch" if reason == "no_sketch" else "failed"
            result.why = f"{run['status']} ({reason}): {error.get('message')}"[:300]
            return
        completed = _last(events_of(run_id), "run.completed")
        result.workflow_id = completed.get("workflow_id")
        if result.workflow_id is None:
            result.outcome, result.why = "failed", "verified, but no workflow"
            return
        workflow = self.api._call("GET", f"/workflows/{result.workflow_id}")
        result.workflow_kind = workflow.get("kind")
        result.outcome = "hybrid" if result.kind == "hybrid" else "sketch"
        result.steps = [
            {
                "seq": s["seq"],
                "instruction": s.get("instruction_text"),
                "sketch": bool(s.get("sketch")),
                "performed_by": s.get("performed_by"),
            }
            for s in workflow.get("steps") or []
        ]
        result.reverify = self._refusal("POST", f"/workflows/{result.workflow_id}/reverify", None)
        body = {"revision": workflow.get("revision", 1), "inputs": {}}
        result.do_it = self._refusal("POST", f"/workflows/{result.workflow_id}/run", body)

    def _refusal(self, method: str, path: str, body: dict[str, Any] | None) -> str:
        """The refusal's reason, or `allowed` (then the run it started is cancelled at once)."""
        try:
            run = self.api._call(method, path, body)
        except urllib.error.HTTPError as e:
            try:
                details = json.loads(e.read() or b"{}").get("error", {}).get("details") or {}
            except ValueError:
                details = {}
            return str(details.get("reason") or f"http_{e.code}")
        self.api._call("POST", f"/runs/{run['id']}/cancel")
        return "allowed"


def _last(events: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    found = [e for e in events if e.get("type") == kind]
    return found[-1] if found else {}


# --- the database (guides, llm_calls) ------------------------------------------------------------------


def guide_row(run_id: str) -> dict[str, Any] | None:
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import GuideRow

    async def q(s: Any) -> dict[str, Any] | None:
        row = await s.scalar(select(GuideRow).where(GuideRow.run_id == UUID(run_id)))
        if row is None:
            return None
        return {
            "source": row.source,
            "confidence_level": row.confidence_level,
            "llm_calls": row.llm_calls,
            "answer": row.answer,
        }

    result: dict[str, Any] | None = _db(q)
    return result


def usage(since: datetime, until: datetime, models: list[str] | None = None) -> tuple[int, int, str | None]:
    """LLM calls (one per call, not per attempt), their tokens in and out, and the provider trouble seen."""
    from sqlalchemy import select

    from app.db import LLMCallRow

    async def q(s: Any) -> tuple[int, int, str | None]:
        rows = list(await s.scalars(select(LLMCallRow).where(LLMCallRow.created_at.between(since, until))))
        tokens = sum((r.tokens_in or 0) + (r.tokens_out or 0) for r in rows)
        statuses = [r.status for r in rows if models is None or r.model in models]
        return len({r.call_id for r in rows}), tokens, trouble_of(statuses)

    result: tuple[int, int, str | None] = _db(q)
    return result


# --- report -------------------------------------------------------------------------------------------------


RUN_AGAIN = ("not_run", "quota", "llm_down", "signed_in")


def summary(results: list[GuideResult]) -> dict[str, Any]:
    ran = [r for r in results if r.outcome not in RUN_AGAIN]
    guides = [r for r in ran if r.guide_llm_calls is not None]
    calls = [r.guide_llm_calls for r in guides if r.guide_llm_calls is not None]
    # A hybrid's tokens include its planning and real steps: E4 is about the guide, so only the others count.
    tokens = [r.tokens for r in guides if r.kind != "hybrid"]
    return {
        "tasks": len(results),
        "ran": len(ran),
        "kinds": {k: sum(r.kind == k for r in ran) for k in KINDS},
        "guided": sum(r.guided for r in results),
        "sketches": sum(r.outcome in ("sketch", "hybrid") for r in results),
        "no_sketch": sum(r.outcome == "no_sketch" for r in results),
        "separation_failures": [r.name for r in results if r.separated is False],
        "median_guide_llm_calls": statistics.median(calls) if calls else None,
        "median_tokens": statistics.median(tokens) if tokens else None,
        "max_tokens": max(tokens) if tokens else None,
        "still_to_run": [r.name for r in results if r.outcome in RUN_AGAIN],
    }


def markdown(results: list[GuideResult]) -> str:
    s = summary(results)
    lines = [
        f"**{s['guided']}/{s['tasks']} gave a guide or a text answer** ({s['sketches']} sketches, "
        f"{s['no_sketch']} no-sketch answers). Kinds run: {s['kinds']}. Separation failures: "
        f"{s['separation_failures'] or 'none'}. Median guide LLM calls: {s['median_guide_llm_calls']}; "
        f"tokens per guide: median {s['median_tokens']}, max {s['max_tokens']}.",
        "",
        "| Task | Kind | Outcome | Confidence | Guide calls | Tokens | Separated | Source | Why |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        mark = "✅" if r.guided else "❌"
        source = f"[{(r.source or {}).get('title') or 'page'}]({r.source['url']})" if r.source else "—"
        separated = {True: "✅", False: "❌", None: "—"}[r.separated]
        why = (r.why or "").replace("|", "/").replace("\n", " ")[:120]
        lines.append(
            f"| {r.name} | {r.kind} | {mark} {r.outcome} | {r.confidence or '—'} | {r.guide_llm_calls} "
            f"| {r.tokens} | {separated} | {source} | {why} |"
        )
    lines += ["", "## Steps", ""]
    for r in results:
        if not r.steps and not r.answer:
            continue
        lines.append(f"### {r.name}")
        lines.append("")
        for st in r.steps:
            tag = "sketch" if st["sketch"] else ("you" if st["performed_by"] == "human" else "recorded")
            lines.append(f"{st['seq']}. ({tag}) {st['instruction']}")
        if r.answer:
            lines.append(f"No sketch. Answer: {r.answer[:600]}")
        lines.append("")
    return "\n".join(lines)


def load_saved(path: Path) -> dict[str, GuideResult]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {r["name"]: GuideResult(**r) for r in data.get("results", [])}


def write_results(out: Path, gate_file: Path, results: list[GuideResult]) -> None:
    """After every task, so a stopped run keeps what it did."""
    data = {"summary": summary(results), "results": [asdict(r) for r in results]}
    gate_file.write_text(json.dumps(data, indent=1), encoding="utf-8")
    (out / "gate.md").write_text(markdown(results) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="benchmarks.guide_gate", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    parser.add_argument("--only", nargs="*", default=[], help="task names to run (default: all)")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--out", type=Path, default=Path("benchmarks/results/guides"))
    parser.add_argument("--fresh", action="store_true", help="start over (default: resume)")
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    gate_file = args.out / "gate.json"
    saved = {} if args.fresh else load_saved(gate_file)
    all_tasks = load_tasks()
    if args.only:
        tasks = [t for t in all_tasks if t.name in args.only]
    else:
        tasks = [t for t in all_tasks if t.name not in saved or saved[t.name].outcome in RUN_AGAIN]
    runner = GuideRunner(args.api_url)
    runner.models = provider_models()[1]
    for task in tasks:
        print(f"== {task.name} ({task.kind}): {task.request.get('task') or task.prompt}", flush=True)
        r = runner.run(task)
        saved[task.name] = r
        print(f"   -> {r.outcome} in {r.seconds} s, guide calls {r.guide_llm_calls}, {r.tokens} tokens, "
              f"confidence {r.confidence}: {r.why or ''}", flush=True)  # fmt: skip
        write_results(args.out, gate_file, [saved[t.name] for t in all_tasks if t.name in saved])
    results = [saved.get(t.name) or GuideResult(t.name, t.kind) for t in all_tasks]
    write_results(args.out, gate_file, results)
    print("\n" + markdown(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
