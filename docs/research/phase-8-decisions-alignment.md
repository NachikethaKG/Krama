# Phase 8 Decisions & Alignment: sketch guides

- **Phase:** 8 (idea #499; spike #500)
- **Document type:** Decision record + research summary (for Nachiketha to read; for both agents to build on)
- **Decided by:** Vishwas, 2026-12-02: **every recommended option**. Nachiketha is away, so Vishwas also took the
  decisions in Nachiketha's areas. The architecture changes go into ADR 0015 (sketch guides).
- **Written by:** Claude Code on Vishwas's laptop, 2026-12-02, from
  [`phase-8-vishwas-sketch-guides-spike.md`](phase-8-vishwas-sketch-guides-spike.md).
- Decisions in Nachiketha's areas (`frontend/`, `packages/`, `policy/`, `observer/`, `validation/`, `export/`) are
  marked **[N]**. Nachiketha is away; Vishwas takes them. Nachiketha: if you disagree with one, raise it on the
  issue it applies to.

---

## 1. Research in five minutes

From one web search to a validated tutorial, **5/5 guides** (Windows printer, Android hotspot, a Samsung TV from
two pages, Trello's "create a board") took **2–3 LLM calls each**, under a minute, on Groq's free tier. The
pipeline: a **lean search** (Groq `browser_search`: official page first 4/4, 3–6k tokens), Krama's browser opening
the page **with its collapsed sections expanded** (3 of 4 makers hide the steps), **one draft call** (steps plus a
JSON description of each screen, each step quoting the page), **code checks and repair**, **one re-ask** when a
target is on no screen (needed 3/5, fixed 3/3), screens **drawn by code**, and the steps **replayed** on those
pages with Krama's executor and recorder (**0 LLM calls**, 30/30 steps). The compiler accepted all 5, and one
became an MP4. That MP4's cards say "Verified", which must change. **Confidence set by code was right; the LLM's
claims about which models a page covers were wrong twice.** Gemini's search tool is not on the free key. The
hybrid (trello.com for real to the sign-in form, then sketch screens) worked in one recording.

---

## 2. Decisions

Each table keeps the options that were weighed. The recommended one is **bold**.

### 2.1 Sources

| # | Question | Options | Recommended |
|---|---|---|---|
| S1 | Which search | (a) Gemini + Google Search tool (not on the free key: 429); (b) **Groq `gpt-oss` + `browser_search`, "search once, don't open pages", behind a `GuideSearch` port with a fake for tests**; (c) a keyed search API (Tavily, Brave), each needing another sign-up | **(b)**. (c) only if (b) stops working. Sketch guides then need `GROQ_API_KEY`, whatever `LLM_PROVIDER` is; without it the feature is off |
| S2 | What counts as official | (a) the LLM says so (it invented coverage once); (b) **code: the URL's host is the maker's domain from a small table we keep (brand → domains), or, for a web app, the app's own domain or its documented help domain**; anything else is not official | **(b)** |
| S3 | Reading the page | **Krama's browser opens it, as on any site: consent per ADR 0013, CAPTCHA pauses (no bypass, AGENTS.md §4), then opens collapsed sections (`<details>`, `aria-expanded=false`, else a style that shows the article's hidden text) and takes the article's text, at most ~6k characters, as untrusted data** | — |
| S4 | PDF manuals (the model-specific source for TVs) | (a) in Phase 8; (b) **later: a follow-up issue. A TV guide from the maker's generic page is Medium, and says so** | **(b)** |

### 2.2 Drafting and confidence

| # | Question | Options | Recommended |
|---|---|---|---|
| D1 | What the LLM writes | (a) the HTML of each screen; (b) **one structured `GuideDraft`: screens (title, layout, items) and steps (screen, target label, action, instruction, a quote from the page, risky or not)** | **(b)**. 1.4–2.5k tokens in, ≤1.4k out |
| D2 | Checking the draft | **Code: every quote must be on the page and every target on its screen (after a repair: duplicate labels, a step filed under the neighbouring screen). Otherwise one re-ask listing the problems; still wrong → no sketch, a text answer with the source link** | — |
| D3 | Who sets confidence | (a) the LLM; (b) **code. High: official, and the page names the user's model, year or version (or it is a web app's own current help). Medium: official, but the page names none of them, or another model. Low: not official** | **(b)** |
| D4 | What Low gets | (a) a sketch guide marked Low; (b) **no sketch: a text answer with the sources found** ("a confident video with a wrong menu path is worse than a text answer") | **(b)** for Phase 8 |
| D5 | Questions asked first | **Kind of device (TV, phone or tablet, computer program, website), brand, model, software version if known. The kind picks the frame; the LLM never does (it drew a TV as a window)** | — |
| D6 | Model chain | **The production Groq chain for the draft and re-ask (`GROQ_MODELS`); the search uses `gpt-oss-20b` first (it has its own daily budget)** | — |

### 2.3 Drawing and making the tutorial

| # | Question | Options | Recommended |
|---|---|---|---|
| G1 | Drawing | (a) the LLM writes HTML; (b) the LLM writes SVG (no element the recorder can use); (c) **code draws each screen from the draft: one sketch style per device kind, real controls with accessible names, no script, every label escaped, a "your screen should look roughly like this" note in every frame** | **(c)**: 0 tokens a screen, safe by construction |
| G2 | Recording | (a) the step agent "uses" the sketch pages (LLM calls for no gain); (b) **a run like a reverify: the draft's steps become an approved plan, the executor runs it on the sketch pages, and the run stores a workflow, so the compiler, player, video, translation and voices work as today** | **(b)** |
| G3 | Serving the pages | **A reserved origin (`https://sketch.krama.invalid`) answered by Playwright route interception from the guide's stored screens; every other request from that run is blocked** | — |
| G4 | Finding targets on sketch pages | **Exact role and name only; no text, vision or healing fallback** (one run "clicked" a heading) | — |
| G5 | Font [N] | **Bundle one OFL handwriting font with the renderer** (today's look depends on Windows' "Segoe Print"); license checked in the PR | — |

### 2.4 Keeping sketch guides apart (contracts, ADR 0015)

| # | Question | Options | Recommended |
|---|---|---|---|
| P1 | How a workflow says it is a sketch | (a) a new `status`; (b) **a new field `kind: verified \| sketch \| hybrid` (default `verified`), plus `confidence_level: high \| medium` and `sources: [{url, title}]`; per step, `sketch: true` for drawn screens** | **(b)**: status keeps its lifecycle meaning. A `contract-change` PR |
| P2 | What a sketch can't do | **No reverify, no drift check, no "do it for me", no self-heal, no "verified" badge or count in metrics; search lists sketch guides under their own label** | — |
| P3 | Player and video [N] | **No "Verified" card for `kind != verified`: "Sketch guide · based on <source> · <date>" and the approximate notice. Hybrid: the real part is labelled as recorded, and the hand-over step says where the sketch begins** | — |
| P4 | Safety [N] | **The sensitive-kinds refusal (banking, payments, government identity, health) also applies to the device or app named, before any search. Risky steps (reset, delete, factory settings) are flagged by the policy classifier on the instruction text and shown with the same warning as in verified tutorials** | — |

### 2.5 Product [N]

| # | Question | Recommended |
|---|---|---|
| U1 | Where it is offered | **On the new-task page: "A device or app" next to "A website" (the questions in D5). On a site that needs a sign-in: "Continue without signing in (sketch guide)" next to "Sign in", which stays first** |
| U2 | Order | **Device guides first; hybrid after them in the same phase** |

### 2.6 Exit gate (v1.5)

| # | Criterion | Recommended |
|---|---|---|
| E1 | Guides | **≥ 12 tasks over 4 kinds (TV, phone, desktop program, web app hybrid), none of them sensitive: ≥ 10 produce a guide or a correct refusal; every guide's steps match its source page; every confidence label right** |
| E2 | Followable | **The owner follows ≥ 4 of them on a real device (this laptop's Windows, a phone) and finishes each** |
| E3 | Separation | **0 sketch guides shown or counted as verified; reverify and do-it refuse them** |
| E4 | Cost | **Median ≤ 3 LLM calls a guide; ≤ 15k tokens** |
| E5 | No regressions | **Gitea benchmark at or above v1.4 (5/6)** |

---

## 3. Proposed sprint plan

| Batch | Items | Size | Area |
|---|---|---|---|
| B: contract | `kind`, `confidence_level`, `sources`, step `sketch`; `POST /guides` request (kind, brand, model, version, task); ADR 0015 | S–M | contracts, docs |
| C: backend | `GuideSearch` port (Groq lean search) and fake (M); page reader with expanded sections (S); `GuideDraft` writer, checks, repair, re-ask, confidence (M); sketch renderer, sketch origin and the replay-style run (M–L); policy: device/app refusal, risky-step flags (S, [N]) | L | vishwas, policy [N] |
| D: frontend and video | "A device or app" flow, sketch player labels, sources and confidence, separate listing; video cards (P3); bundled font | L | [N] |
| E: hybrid | Real recording to the sign-in wall (wait for the form), the hand-over step, then sketch screens; "Continue without signing in" | M–L | both |
| Gate | Task set, scoring sheet, the run, v1.5 notes | M | shared |
| Later | PDF manuals as sources (S4); Low-confidence sketches (D4) | — | — |

B and C go in one PR, D in a second, and E in a third, each self-merged when CI is green.
