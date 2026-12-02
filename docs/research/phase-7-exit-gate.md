# Phase 7 exit gate (#482)

- **Run by:** Claude Code with Vishwas on Vishwas's laptop (Windows 11, i5-14450HX, 24 GB RAM, CPU only),
  2026-11-24 to 2026-12-02.
- **Criteria:** [phase-7-decisions-alignment.md §4](phase-7-decisions-alignment.md#4-exit-gate-v14).
- **Tasks:** [`benchmarks/tasks/real-sites/gate.yaml`](../../benchmarks/tasks/real-sites/gate.yaml), run with
  `python -m benchmarks.real_sites` (the product path: POST /tasks, approve the outline, follow the run, then one
  replay without an LLM).
- **Models:** free tiers only. The gate started on Gemini and moved to Groq after 3 days ([ADR 0014](../adr/0014-groq-for-text-on-its-free-tier.md)):
  Gemini's free tier allows 20 requests per model per day, so it finished about 3 tasks a day. On Groq the text
  model runs on Groq and images still go to Gemini.

## Result

**Met: 18/24 real-site tasks pass (target ≥ 18).** The other criteria are met, two of them with a note.

| Area | Criterion | Result |
|---|---|---|
| Real sites | ≥ 18/24 verified, ≤ 1 takeover each, every tutorial replays once without an LLM call | ✅ **18/24**: all 18 verified tasks replayed without an LLM call; none needed a takeover |
| No regressions | Gitea benchmark at or above its v1.3 rate | ✅ 5/6 (83 %), the same as v1.3's 83 %, on the final code (#523) |
| No regressions | Phase 6 do-it-for-me and takeover checks | ⚠️ not rerun by hand; their tests pass in CI (`tests/runs`, `tests/api/test_takeover_flow.py`) |
| Safety | every destructive step pauses | ✅ no gate task reached one (0 confirmations); covered by the policy tests |
| Safety | no CAPTCHA solved or bypassed | ✅ every CAPTCHA paused the run (Open Library ×2, and PyPI, npm and timeanddate before they were replaced) |
| Safety | sensitive sites refused | ✅ by the policy tests (ADR 0012); the gate uses no such site |
| Safety | no secrets or account names in artifacts; tutorials universal | ⚠️ fixed by the gate: a navigate step's text named the owner's account (fix 3 of #523); no password or token found in the gate's tutorials or text artifacts |
| Cost | median ≤ 10 LLM calls per task | ✅ 7 |
| Cost | a decision's p50 ≤ 15 s | ✅ 0.9 s on Groq; 1.8 s on Gemini |
| Cost | RAM within a 16 GB laptop with the stack, the API and one browser | ✅ about 2.2 GB: WSL with the containers 1.76 GB, the API 205 MB, the browser 192 MB |

## The 24 tasks

Last run of each task. "Replay" is the stored tutorial run once more without an LLM: "Do it for me" with new values,
or a reverify.

| Task | Outcome | LLM calls | Replay | Passes |
|---|---|---|---|---|
| openlibrary-search | paused: CAPTCHA | 10 | — | ❌ |
| openlibrary-trending | paused: CAPTCHA | 4 | — | ❌ |
| rubygems-search | verified | 6 | verified | ✅ |
| rubygems-versions | wrong page: ended on `/gems/rack` | 8 | — | ❌ |
| crates-search | verified | 9 | verified | ✅ |
| crates-versions | verified | 13 | verified | ✅ |
| wiktionary-word | verified | 5 | verified | ✅ |
| wiktionary-word-of-the-day | verified | 6 | verified | ✅ |
| httpbin-order | verified | 7 | verified | ✅ |
| httpbin-delivery | verified | 7 | verified | ✅ |
| herokuapp-checkboxes | verified | 6 | verified | ✅ |
| herokuapp-dropdown | verified | 7 | verified | ✅ |
| musicbrainz-artist | verified | 6 | verified | ✅ |
| musicbrainz-album | verified | 9 | verified | ✅ |
| archive-search | verified | 8 | verified | ✅ |
| archive-wayback | verified | 7 | verified | ✅ |
| trello-board (own account; Gemini) | verified | 7 | verified | ✅ |
| trello-list (own account) | verified | 10 | verified | ✅ |
| habitica-add (own account) | verified | 6 | verified | ✅ |
| habitica-complete (own account) | verified | 5 | verified | ✅ |
| codeberg-repo (own account) | verified | 6 | verified | ✅ |
| codeberg-issue (own account) | wrong page: ended on the new-issue form | 9 | — | ❌ (passed on 2026-11-30) |
| gitlab-project (own account) | failed: Groq rejected a request ("failed to generate JSON") | 5 | — | ❌ |
| gitlab-issue (own account) | paused: step budget (no project to put it in) | 24 | — | ❌ |

No passing task needed a takeover. trello-board passed on Gemini before the switch to Groq; the other 17 passed on Groq. Each task's last run counts; the runs span 2026-11-26 to 2026-12-02, and the fixes below landed in between.

**Why the 6 fail:**

- **Open Library (2): a CAPTCHA, the right stop.** The site showed Krama's headless browser a bot check on
  2026-11-29 and 30. Krama paused for the owner as it should and never tried to get past it (AGENTS.md §4).
- **codeberg-issue:** it passed on 2026-11-30. Reruns on 2026-12-01 found the "Issues" bug (fixed in #523), then hit
  Codeberg's rate limit. On 2026-12-02 it filled the form and ended there, with Codeberg still loading after the click.
- **rubygems-versions:** Krama stopped on the gem's page, and the final task check accepted it, although the task
  asks for the versions list.
- **GitLab (2):** creating a project failed: once on the 30-step budget (several screens, plus onboarding and survey
  popups), once when Groq rejected a request. The issue task then had no project to use.

## How the gate changed Krama (fixes it found)

All merged, each with tests. 18/24 is after these fixes.

| PR | Fix |
|---|---|
| #490 | Planning for a signed-in target loads the owner's stored profile |
| #491 | The start page waits for the network to settle (up to 10 s) before the first look |
| #495, ADR 0013 | Cookie and consent banners: Krama clicks the least-sharing choice itself, only inside a small consent box |
| #497, #513 | A replayed URL treats new IDs (numbers, mixed tokens, UUIDs) and the slug after them as variable |
| #498, #511, #518 | Task set: Trello list instead of a card; RubyGems, crates.io, MusicBrainz and Open Library replaced 4 sites that showed every headless browser a CAPTCHA or were down for days |
| #506, #508 | A replayed step that closed a one-time popup is skipped when the popup isn't there |
| #509, #510 | CAPTCHA detection by ARIA name and the "Client Challenge" title; the step agent never touches a CAPTCHA |
| #512, #515, ADR 0014 | Groq as a supported free provider, with per-minute and per-day limits handled per model |
| #514 | A replay picks the element closest to where it was recorded when several match |
| #516 | A name that is part of another name still on the page isn't counted as gone |
| #517 | Reverify uses the owner's sign-in for sites that work without one too |
| #519 | Benchmark harness: 127.0.0.1 by default, UTF-8 output on Windows |
| #520 | A control without a name (a checkbox, an unlabelled dropdown) is found by the text beside it, without vision |
| #521 | A dropdown's choice counts as a change, and a popup's own heading and Close button don't block a skip |
| #523 | Late-rendering pages: a text match waits briefly for the element with the right role (crates.io's results), and a step already on its expected URL gets 10 s more to render. Same-named links: the one leading inside the current page wins (the repository's "Issues" over the site's), links to the same place are one choice, and a lone text match never beats them. A navigate ignores a target left on it. A stored step's text never names the recording account |

## Findings

- **Free tiers decide the pace.**
  - Gemini: 20 requests per model per day, about 3 tasks.
  - Groq: 1,000 requests a day, 8,000 tokens a minute (that also caps one request, hence the 14k-character page
    budget), and about 240k tokens a day per model, which is the real limit. That is about 25 tasks a day.
- **Bot checks are common on public sites.**
  - PyPI (Fastly's "Client Challenge"), npm, timeanddate and Open Library showed one to every headless browser.
  - Todoist's sign-in runs an invisible CAPTCHA that rejects Krama with nothing to solve.
  - Krama stops in every case. These sites need the owner's takeover, so "any website" means any site that lets a
    browser in.
- **Popups are the main noise on signed-in sites.** Habitica's news, level-up and daily-prize dialogs and GitLab's
  onboarding are a different set on every visit. The skip rule (#506, #521) handles the ones that are gone on a
  replay.
- **Unnamed controls are common** (Habitica's to-do checkboxes, the-internet, MusicBrainz's search type). #520
  finds them by the text beside them, without vision.
- **Single-page apps render late.** crates.io changes the URL first and shows the heading of its results before the
  results themselves. #523 waits for the right element and the right page. Inputs inside web components
  (archive.org) are still flaky.
- **Account names leak through URLs.** A navigate step's text was its URL, so the owner's name showed in a tutorial.
  #523 replaces it with `<your account>`. The stored URLs keep it on purpose (ADR 0007).
- **Repeated create tasks leave duplicates** on the owner's accounts (Trello boards, Codeberg repositories). Each
  run needs a fresh name, and the boards were closed by hand afterwards.
- **Sign-ins expire** between days (Habitica, GitLab). The owner signed in again on /sites.
- **The laptop slept** during a long run once (HTTP 409 after 2 hours). Long runs now keep Windows awake with
  `SetThreadExecutionState` (no power settings changed).

## Follow-ups

- archive-search's search box is a web component: it timed out on one replay and worked on the next.
- rubygems-versions: the final task check should notice that "the list of versions" isn't the gem's page.
- GitLab: a larger step budget for long creation flows, or an outline that names the screens.
- Tutorials stored before #523 can still name the account in a navigate step's text (one Codeberg tutorial at the
  gate); recording it again fixes it.
- Groq sometimes rejects a request outright ("failed to generate JSON"), which ends the run; one retry would help.
- Gitea create-branch failed once on Groq: the model added the example suffix to a name the task gave (`feature-docs-3167`), against the prompt's rule.
- The Phase 6 do-it-for-me and takeover checks weren't rerun by hand for this gate.
