"""The Phase 8 guide gate (#534): its task list and scoring, without the API."""

from app.contracts_gen.guide_schema import GuideRequest

from benchmarks.guide_gate import KINDS, GuideResult, load_tasks, markdown, summary


def test_the_task_list_covers_four_kinds_with_valid_requests() -> None:
    tasks = load_tasks()
    assert len(tasks) >= 12
    assert len({t.name for t in tasks}) == len(tasks)
    assert {t.kind for t in tasks} == set(KINDS)
    for t in tasks:
        if t.kind == "hybrid":
            assert t.target.startswith("https://") and t.prompt and not t.request
        else:
            GuideRequest.model_validate(t.request)  # the contract the API checks
            assert t.request["device_kind"] == t.kind


def _guide(name: str, kind: str = "phone", **over: object) -> GuideResult:
    sketch = kind != "hybrid"
    r = GuideResult(
        name, kind, outcome="hybrid" if kind == "hybrid" else "sketch", guide_llm_calls=2, tokens=6000,
        workflow_id="w", workflow_kind=kind if kind == "hybrid" else "sketch",
        steps=[
            {"seq": 1, "instruction": "Open Settings", "sketch": sketch, "performed_by": "agent"},
            {"seq": 2, "instruction": "Tap Display", "sketch": True, "performed_by": "agent"},
        ],
        reverify="sketch_guide", do_it="sketch_guide", source={"url": "https://help.example/a", "title": "A"},
        confidence="high",
    )  # fmt: skip
    for k, v in over.items():
        setattr(r, k, v)
    return r


def test_separation_needs_a_sketch_kind_flags_and_both_refusals() -> None:
    assert _guide("a").separated is True
    assert _guide("h", "hybrid").separated is True
    assert _guide("a", workflow_kind="verified").separated is False
    assert _guide("a", reverify="allowed").separated is False
    assert _guide("a", do_it="allowed").separated is False
    unflagged = [{"seq": 1, "instruction": "x", "sketch": False, "performed_by": "agent"}]
    assert _guide("a", steps=unflagged).separated is False
    assert GuideResult("n", "tv", outcome="no_sketch").separated is None


def test_summary_counts_answers_as_guided_and_leaves_hybrid_tokens_out() -> None:
    results = [
        _guide("a", guide_llm_calls=1, tokens=4000),
        _guide("b", guide_llm_calls=3, tokens=9000),
        _guide("h", "hybrid", guide_llm_calls=2, tokens=50000),
        GuideResult("n", "tv", outcome="no_sketch", guide_llm_calls=1, tokens=2000, answer="See the manual"),
        GuideResult("q", "tv", outcome="quota"),
        GuideResult("f", "computer", outcome="failed", why="no sketch origin"),
    ]
    s = summary(results)
    assert s["guided"] == 4 and s["sketches"] == 3 and s["no_sketch"] == 1
    assert s["median_guide_llm_calls"] == 1.5
    assert s["max_tokens"] == 9000
    assert s["still_to_run"] == ["q"]
    assert s["separation_failures"] == []
    text = markdown(results)
    assert "1. (recorded) Open Settings" in text and "No sketch. Answer: See the manual" in text
