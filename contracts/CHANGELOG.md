# Contracts changelog

Every change to `contracts/` is listed here. Additive change = minor version bump; breaking change = major bump + ADR.

## 1.25 (#533)

Hybrid guides (ADR 0015). Additive.

- `events.schema.json` v1.8: `RunPausedEvent.sketch_available`, true on an `auth_wall` pause of a task run while
  sketch guides are on. `POST /runs/{id}/sketch` then continues without signing in: the steps so far stay
  recorded, one hand-over step (`performed_by: human`) says where the sketch begins, and the rest of the task is
  drawn from the site's own help. New `RunSketchingEvent` (`run.sketching`): the hand-over `step_seq`, the new
  `total_steps` and the `source`. The run completes with a workflow of `kind: "hybrid"`, or fails with
  `details.reason: no_sketch` like a guide run.
- `run.schema.json` v1.6: `RunSketchRequest` (`step_seq`), the body of `POST /runs/{id}/sketch`. `409 conflict`
  unless the run is paused there with `sketch_available`; `503 llm_unavailable` when sketch guides are off.

## 1.24 (#532)

Sketch guides in the UI (ADR 0015). Additive.

- `health.schema.json` v1.2: `HealthResponse.guides`, true when sketch guides are on (the server has a Groq key).
  The new-task page offers "A device or app" only then.

## 1.23 (#527)

Sketch guides (ADR 0015). Additive.

- `common.schema.json` v1.5: `WorkflowKind` (`verified`, `sketch`, `hybrid`), `ConfidenceLevel` (`high`, `medium`),
  `GuideSource` (`url`, `title`).
- `workflow.schema.json` v1.7: `Workflow.kind` (absent = `verified`), `Workflow.confidence_level` and
  `Workflow.sources`; `WorkflowSummary.kind` and `WorkflowSummary.confidence_level`. A sketch or hybrid workflow
  is never replayed: reverify, regenerate, "do it for me" and scheduled validation refuse it (`409 conflict`,
  `details.reason: sketch_guide`).
- `step.schema.json` v1.5: `Step.sketch`, the step ran on a drawn sketch screen.
- `run.schema.json` v1.5: `RunKind` `guide`. A guide run that can't make a followable sketch fails with
  `error.details.reason: no_sketch`, plus `why`, `answer` (a text answer) and `sources`.
- New `guide.schema.json` v1.0: `GuideRequest` (`device_kind`, `brand`, `model?`, `version?`, `task`, `language`),
  the body of `POST /guides`.

## 1.22 (#474)

Sign in to any site (ADR 0012). Additive.

- `site.schema.json` v1.1: `SiteProfile.site` may be an origin (`https://host`), not only `github` or `gitea`;
  `SiteProfile.sign_in_hosts`; `SiteSignInRequest` (`url`, `terms_ok: true`).
- `docs/api-contract.md`: `POST /sites/sign-in` with a `SiteSignInRequest`; `DELETE /sites/profile?site=` for any
  site key. A sensitive site (banking, payments, government identity, health) is refused with
  `422 validation_error`, `details.reason: sensitive_site`, by `POST /tasks` and the sign-in endpoints.

## 1.21 (#466)

Look before each step (ADR 0011). Additive, plus one relaxation.

- `plan.schema.json` v1.2: `PlanMode` (`upfront`, `steps`), `Plan.mode` (absent = upfront), `Plan.outline`
  (`OutlineItem`: `seq`, `text`). **Relaxed:** `Plan.steps` may be empty, for step-mode plans; the API still
  requires at least one step in an upfront plan.
- `events.schema.json` v1.7: `step.decided` (`step_seq`, `outline_seq`, `thought`, `action`, `target`), and pause
  reasons `no_progress` (3 decisions in a row changed nothing) and `step_budget` (20 steps or 25 LLM calls).
- A step-mode run's `run.started.total_steps` is the number of outline items.
- `step.schema.json` v1.4: `Step.section`, the outline item a step-mode step belongs to.
- `tutorial-spec.schema.json` v1.1: `Scene.section`, copied from the step; the step list shows it when it
  changes.

## 1.20 (#463)

Phase 7 quick fixes. Additive.

- `step.schema.json` v1.3: `ObservedState.query`, the URL's query string (masked). `url_matches` is tried on the
  path first, then on `path?query`, so stored path-only patterns keep passing and search pages can be checked.
- `events.schema.json` v1.6: `ObservedSummary.url` (in `step.failed`) is the path plus `?query` when the page
  has one; still a string.

## 1.19 (#421)

Multiple languages, backend (#132). Additive.

- `common.schema.json` v1.4: `Language` (`en`, `hi`, `kn`, `de`, `es`, `fr`).
- `export.schema.json`: `CreateExportRequest.language` and `Export.language` (default `en`); `voice` may be `silent`.
- `tutorial-spec.schema.json`: `TutorialSpec.language` (default `en`).
- `workflow.schema.json` v1.6: `Translation` (status, title, steps), `TranslatedStep`, `TranslationStatus`.
- `docs/api-contract.md`: `GET /workflows/{id}/translations/{language}`; exports take `language`.

## 1.18 (#404)

Do it for me in the user's own account (ADR 0007). Additive, plus one relaxation.

- `run.schema.json` v1.4: `RunKind` gains `sign_in` (sign in by hand in a takeover; no steps, no workflow).
- `events.schema.json` v1.5: `run.completed.workflow_id` is optional and nullable (null for a sign_in run).
- `workflow.schema.json` v1.5: `WorkflowVersion.recorded_as`; `WorkflowInputList.sign_in_site`.
- New `site.schema.json` v1.0: `SiteProfile`, `SiteProfileList`.
- `docs/api-contract.md`: `GET /sites/profiles`, `POST /sites/{site}/sign-in`, `DELETE /sites/{site}/profile`;
  `POST /workflows/{id}/run` refuses with `409 site_sign_in_needed` without the user's session on that site.

## 1.17 (#415)

Workflow search (#135). Additive.

- `workflow.schema.json` v1.4: `WorkflowSummary.last_validated_at`, `score` and `match` (`WorkflowMatch`:
  step_seq, snippet with `<mark>` around matched words), all optional and nullable.
- `docs/api-contract.md`: `GET /workflows` gains `q` (search, ranked by text x status x freshness, offset paging),
  `status` (now applied; it was ignored) and `offset`.

## 1.16 (#406)

Human takeover (#131, ADR 0008). Additive.

- `common.schema.json` v1.3: `PerformedBy` (`krama` | `human`), `HandBackDone` (`barrier` | `step` | `rest`),
  `TakeoverEndReason` (`handed_back` | `idle` | `closed` | `cancelled`).
- `run.schema.json` v1.3: `Run.takeover` (`RunTakeover`: step_seq, started_at, last_input_at; null when nobody has
  control), `RunHandBackRequest` (step_seq, done).
- `events.schema.json` v1.4: `run.paused.takeover_available` (default false); `step.verified.performed_by`
  (default krama); new events `takeover.started` {step_seq} and `takeover.ended` {step_seq, reason, done?}.
- `step.schema.json` v1.2: `Step.performed_by` (default krama).
- New `takeover.schema.json` v1.0: `TakeoverInput` (`mouse`, `key`, `text`) and `TakeoverServerMessage` for the
  screen WebSocket.
- `docs/api-contract.md`: `POST /runs/{id}/takeover`, `POST /runs/{id}/handback`, `WS /runs/{id}/screen`.

## 1.15.1 (#437)

Naming only, no change on the wire. `WorkflowInput.steps` items get the title `StepSeq`: without it the Python
generator named them `Step`, which clashed with the `Step` model in the OpenAPI document (FastAPI renamed both to
`app__contracts_gen__..._Step`).

## 1.15 (#399)

"Do it for me" (#129): run a stored verified workflow for its owner with their own values. Additive.

- `run.schema.json` v1.2: `RunKind` gains `do_it`; `source_workflow_id` is set for reverify and do_it runs.
- `workflow.schema.json` v1.3: `WorkflowInput` (key, label, example, kind `text`, pattern, min_length, steps),
  `WorkflowInputList` (workflow_id, revision, inputs, account) and `RunWorkflowRequest` (revision, inputs).
- `events.schema.json`: `run.completed.workflow_id` names the workflow a do_it run ran.
- `docs/api-contract.md`: `GET /workflows/{id}/inputs`, `POST /workflows/{id}/run`.
- Fixtures: `fixtures/workflow-inputs/` (the Gitea create-repository inputs and a run request).

## 1.14 (#389)

Universal tutorials (#390): a general title instead of the raw request. Additive.

- `plan.schema.json` v1.1: `Plan.title` (string, nullable). The planner writes a short, general name for the
  tutorial with no account, organization, repository or other names from the request. Workflows created from the
  plan take it as their title; plans without one keep using the request.

## 1.13 (#382)

The `auto-updated` badge in real mode (D11, #114). Additive.

- `workflow.schema.json` v1.2: `Workflow.current_version_source` and `WorkflowSummary.current_version_source`
  (`WorkflowVersionSource`, nullable): how the current version was made. With status `verified`, `heal` means a
  self-heal updated it, which the frontend shows as `auto-updated`.

## 1.12 (#377)

The owner's review queue (Phase 4, #115; decisions D8, D11, D12 in `docs/research/phase-4-decisions-alignment.md`).
The frontend called these routes, but they existed nowhere. Additive.

- New `review.schema.json` v1.0: `ReviewItem` (`category`: `outdated|heal_pending|unstable|cant_check`, `reason`,
  `step_seq`, `pending_revision`, `current_revision`, `step_diff`, `actions`), `ReviewItemList`, `ReviewCount`,
  `ReviewActionResult`, `ReviewCategory`, `ReviewAction`.
- New fixture `fixtures/reviews/review-queue.json`: one item per category, for the frontend's mock API.
- `docs/api-contract.md`: `GET /reviews`, `GET /reviews/count`, `POST /reviews/{id}/accept|reject`,
  `POST /workflows/{id}/retry-ai-fix`.

## 1.11 (#354)

MP4 export (Phase 5, #124; decisions D6, D13–D20 in `docs/research/phase-5-decisions-alignment.md`). Additive.

- New `export.schema.json` v1.0: `Export` (`revision`, `preset`, `voice`, `status`, `progress`, sizes, `download_url` /
  `captions_url` when ready, `error` when failed), `CreateExportRequest` (`preset` only), `ExportPreset`
  (`landscape|portrait`), `ExportStatus` (`queued|rendering|ready|failed|expired`), `ExportErrorCode`
  (`narration_failed|render_failed|storage_failed|interrupted|timeout|internal`), `ExportError`.
- New fixtures `fixtures/exports/`: one `Export` per status, and `tiny.mp4` (1 s, 3.5 KB) for the mock export queue.
- `docs/api-contract.md`: `POST /workflows/{id}/exports`, `GET /exports/{id}`, `/download`, `/captions.vtt`.
- `docs/database-schema.md`: the `exports` table (migration in #124).
- Python ports (`backend/app/ports/`): `ExportQueue`, `ExportStore` (+ `ExportJobInput`), `ArtifactFiles`
  (`put_file`, `local_path`, `delete`, `list`) with fakes.

## 1.10 (#345)

Regenerating a workflow that can't heal (#113; D3 in `docs/research/phase-4-decisions-alignment.md`). Additive.

- `task.schema.json` v1.1: `Task.regenerates_workflow_id`, the workflow whose next version this task's verified
  run becomes (set by `POST /workflows/{id}/regenerate`; null for ordinary tasks).
- `docs/api-contract.md`: `POST /workflows/{id}/regenerate` → `202 Task`.
- `docs/database-schema.md`: `tasks.regenerates_workflow_id` (migration in #113).

## 1.9 (#335)

Workflow versions, the step diff and validation results (Phase 4, #108; decisions D1, D5, D6 in
`docs/research/phase-4-decisions-alignment.md`). Additive.

- `workflow.schema.json` v1.1:
  - `Workflow.revision`: the number of the version whose steps and recording are returned (the format field
    `version` stays as is).
  - `WorkflowVersion` (`revision`, `source`: `initial|heal|regenerate|edit`, `status`:
    `current|pending_review|superseded|rejected`, `parent_version_id`, `run_id`, `confidence`, `step_count`,
    `change_summary`) and `WorkflowVersionList` (newest first), the response of `GET /workflows/{id}/versions`.
  - `StepDiff` / `StepChange` (`same|changed|added|removed`, `category`: `behaviour|check|wording|risk`) /
    `FieldChange` (`field`, `from`, `to`): how a version's steps differ from its parent
    (`docs/research/phase-4-vishwas-semantic-step-diff.md`).
  - `ValidationStatus`: `passed|healed|heal_pending|outdated|blocked|skipped`, the result of one validation of a stored
    workflow (used by the `validations` table now, by the validation API later).
- New fixture `fixtures/workflow-versions/gitea-create-repo-versions.json` (a self-heal: v2 renamed "Create Repository"
  to "Make repo"), for the frontend's mock API.
- `docs/api-contract.md`: `GET /workflows/{id}/versions` → `WorkflowVersionList`.
- `docs/database-schema.md`: `workflow_versions`, `validations`, `workflow_steps.version_id`, `workflows.revision` +
  `current_version_id` (migration in #108).

## 1.8 (Phase 3 API)

Accounts, share links and the metrics summary (#94, #96, #102). Additive.

- New `auth.schema.json` v1.0: `User` (no password field, ever) and `LoginRequest` (password at most 128 characters, so argon2 work stays bounded). No sign-up schema: accounts are seeded in the MVP.
- New `share.schema.json` v1.0: `ShareLink` (never the token), `ShareLinkCreated` (`link` + `url`, the only time the token is returned) and `ShareLinkList`.
- New `metrics-summary.schema.json` v1.0: `MetricsSummary` + `TaskMetrics`, the shape of the benchmark reporter's `summary.json` (mirrors `BenchmarkReportData` in `benchmarks/reporter/models.py`).
- `common.schema.json` v1.2: `ErrorCode` gains `unauthorized` (401) and `forbidden` (403, CSRF).
- `docs/api-contract.md`: auth and CSRF conventions; `/auth/login|logout|me`, `/workflows/{id}/shares`, `/shared/{token}` (returns a `Workflow` with `task_id`/`run_id` null), `/metrics/summary`.
- `docs/database-schema.md`: `users`, `sessions`, owners on `tasks`/`workflows`, `tutorial_shares.token_hash` (migrations in #94, #96).

## 1.7 (#253)

Runs that re-verify a stored workflow (#77). Additive.

- `run.schema.json` v1.1: `Run.kind` (new enum `RunKind`: `task` | `reverify`, default `task`) and
  `Run.source_workflow_id` (the stored workflow a reverify run replays). `workflow_id` is documented: null until a
  task run is verified, always null for a reverify run, which stores no new workflow.
- `events.schema.json` v1.3: `RunCompletedEvent.workflow_id` is documented as the re-verified workflow for a reverify
  run (description only).
- `docs/api-contract.md`: `POST /workflows/{id}/reverify` returns a `kind: "reverify"` run; `404` / `409` cases.
- `docs/database-schema.md`: `runs.kind`, `runs.source_workflow_id` (migration in #77).

## 1.6 (#71)

The tutorial spec, plus the scroll a step's bbox was measured at. Additive.

- New `tutorial-spec.schema.json` v1.0: `TutorialSpec` = the output of `packages/tutorial-compiler`
  (`Workflow → TutorialSpec`), read by the player now and the Remotion export in Phase 5. One `Scene` per step with
  `start_ms` on the tutorial timeline, `action`, `caption` (`words` optional), `recording` slice (ms since the
  recording's first event), optional `scroll`, and nullable `camera` / `cursor` / `highlight` (steps without an
  element have none). All times are integer ms; geometry is page CSS px. Based on the #70 design note, moved into
  the contract rules (draft 2020-12, titles, shared `BoundingBox`), with `step_index` renamed `step_seq`.
- `common.schema.json` v1.1: new `ScrollOffset` (`{x, y}`, window scroll in CSS px).
- `step.schema.json` v1.1: `StepTarget.scroll` (optional): the window scroll when the action ran, so a replay places
  the bbox without relying on rrweb's scroll events (they can land just after the click;
  `docs/research/phase-2-vishwas-coordinates.md`). Stored inside `workflow_steps.target` (jsonb): no migration.
- Fixtures: `fixtures/tutorial-spec/gitea-create-repo.json` (compiled by hand from `gitea-create-repo-workflow.json`,
  in a subfolder because every top-level fixture is validated as a `Workflow`); the workflow fixture's steps now
  carry `target.scroll` (step 4 is below the fold: bbox y 936, scroll 544).

## 1.5 (#216)

More reasons a run can pause for a human, and the plan to review after a replan. Additive.

- `events.schema.json` v1.2:
  - `PauseReason` adds `verification_unclear` (a step nothing proved, #45/#53), `replan_review` and `recovery_exhausted` (#55), `sensitive_data` and `prompt_injection` (Policy port pauses, #59).
  - `RunPausedEvent` adds optional `plan_id`: for `replan_review`, the plan with the proposed steps.
- `docs/api-contract.md`: `/runs/{id}/confirm` answers any pause; what allow/deny mean.

## 1.4 (#203)

Two new live-view events and looser keep-alive wording. Additive: no existing event changed.

- `events.schema.json` v1.1:
  - `RunCancelledEvent` (`run.cancelled`): `reason` (new enum `CancelReason`: `user` | `confirmation_denied`), optional `step_seq` (null before the first step). Final event.
  - `RunResumedEvent` (`run.resumed`): `step_seq`, `decision: "allow"`. A paused run continues after `POST /runs/{id}/confirm`.
- `docs/api-contract.md`: the keep-alive is "an SSE comment line", not the exact text `: keep-alive` (FastAPI's built-in SSE sends `: ping`). Lists which events are final.

## 1.3 (#20)

Added hand-crafted, realistic sample fixtures for the "create a repository in local Gitea" workflow.

- Added `contracts/fixtures/gitea-create-repo-workflow.json`:
  - Complete 5-step Verified Workflow (`Workflow` schema v1) based on Together research walkthrough (`assets/phase-f-gitea-create-repo/walkthrough.json`).
  - Covers navigating the `+` menu, clicking "New Repository", filling repo name (`demo-repo`), selecting "Initialize Repository", and clicking "Create Repository".
  - Full viewport bounding boxes, aria/url/dom verification states, and timings.
- Added `contracts/fixtures/gitea-create-repo-events.sse`:
  - Matching SSE event stream (`RunEvent` schema v1) in wire format (`event: <type>\nid: <seq>\ndata: {...}\n\n`).
  - Spans `run.started`, per-step `step.started` -> `step.action_done` -> `step.verified`, and `run.completed`.
- Added `contracts/fixtures/screenshots/*.png`:
  - Hand-captured viewport screenshots for initial dashboard, steps 1-5, and duplicate-name negative case.

## 1.2 (#15)

Initial release/v1 of the Verified Workflow and Step schemas.

- Added `step.schema.json`:
  - `Step`: executed and verified step of a workflow.
  - `StepVerification`: verification outcome with `result` enum (`verified`, `failed`, `skipped`), `method` array (`url`, `dom`, `aria`, `network`, `vision`), and numeric `confidence`.
  - `StepTarget`: target element with optional `bbox` (referencing `common.schema.json#/$defs/BoundingBox`).
  - `StepTiming`: execution timing offsets (`start_ms`, `end_ms`).
  - `ObservedState`: captured page state (`url`, `title`, `headings`, `aria_excerpt`, `screenshot`, `screenshot_path`, `captured_at`).
- Added `workflow.schema.json`:
  - `Workflow`: core verified workflow object, referencing `step.schema.json` via `$ref` in `steps`.
  - `WorkflowStatus` enum: `draft`, `approved`, `running`, `verified`, `failed`, `outdated`.
  - `WorkflowTarget`: target application (`app`, `base_url`).
  - `WorkflowViewport`: recording viewport dimensions (`width`, `height`, `device_scale_factor`).
  - `WorkflowRecording`: recording artifact metadata (`rrweb`, `path`, `event_count`, `started_at`, `ended_at`).
  - `WorkflowSummary` and `WorkflowPage`: paginated summary list models for `GET /workflows`.
- Enums:
  - `status`: `draft`, `approved`, `running`, `verified`, `failed`, `outdated`
  - `action.type`: `click`, `fill`, `select`, `navigate`, `press`, `wait` (from `common.schema.json`)
  - `verification.result`: `verified`, `failed`, `skipped`
  - `risk`: `low`, `medium`, `high` (from `common.schema.json`)

## 1.1 (#22)

- Added `health.schema.json`: `HealthResponse` (`status: "ok"`, `version`), the response of `GET /health`. Additive.

## 1.0 (#14)

First version of the API schemas.

- `common.schema.json`: `Action`, `ActionType`, `Target`, `ElementRef`, `FieldValue`, `ExpectedState` (`url_matches`, `title_contains`, `visible`, `absent`, `field_values`, `checked`), `Risk`, `VerificationMethod`, `BoundingBox`, `ErrorCode`, `ApiError`, `ErrorResponse`
- `task.schema.json`: `Task`, `TaskStatus`, `Interpretation`, `TaskCreateRequest`, `TaskClarifyRequest`
- `plan.schema.json`: `Plan`, `PlanStatus`, `PlannedStep`, `PlanUpdateRequest`, `PlanApproveRequest`, `PlanRejectRequest`
- `run.schema.json`: `Run`, `RunStatus`, `RunPage`, `RunConfirmRequest`
- `events.schema.json`: `RunEvent` = `run.started`, `step.started`, `step.action_done`, `step.verified`, `step.failed`, `run.replanning`, `run.paused`, `run.completed`, `run.failed`

Changes from the draft in `docs/api-contract.md`:
- `POST /runs/{id}/confirm` takes `step_seq` (not `step_id`), matching the events, which identify steps by `seq`.
- SSE keep-alives are comment lines (`: keep-alive`), not a `heartbeat` event. `EventSource` ignores comments, so the frontend needs no handling.
- `Task`, `Plan` and `Run` have `created_at`.
