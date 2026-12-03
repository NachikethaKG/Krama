# Phase 8 spike: an official help page into a followable sketch guide

- **Issue:** #500 (part of the Phase 8 idea #499). Plan: [`phase-8-sketch-guides.md`](../phases/phase-8-sketch-guides.md).
- **Run by:** Claude Code with Vishwas on Vishwas's laptop (Windows 11, i5-14450HX, 24 GB RAM, CPU only),
  2026-12-02. Code: `main` at 420e9bc (v1.4 plus #525, the Groq JSON retry).
- **Scripts and results:** [`assets/phase-8-vishwas-sketch-guides/`](assets/phase-8-vishwas-sketch-guides/). The
  help pages' text and screenshots of real sites are not committed (third-party content); `fetch.py` and
  `hybrid.py` rebuild them. The sketch screens, workflows and tutorial specs are ours and are committed.
- **Rules kept:** public pages only, no account used, nothing typed into a sign-in form, no CAPTCHA met, no
  sensitive site. Free tiers only.

## Question

Can a free-tier LLM turn a device maker's official help page into 3–5 sketch screens good enough to follow on the
real device, using Krama's existing recorder, compiler and player? Is the confidence label right, and what does a
guide cost?

## Short answer

- **Yes, and most of it is code.** All 5 guides (Windows printer, Android hotspot, Samsung TV Wi‑Fi from two
  pages, and Trello's "create a board") went from a web search to a compiled, validated tutorial. One went on to
  an MP4. Each guide took **2–3 LLM calls**: one search and one draft, plus one re-ask for 3 of the 5. The
  screens are drawn by code, and the tutorial is recorded the way a replay runs stored steps, **with no LLM call**.
- **The steps match the official pages.** All 30 final steps quote the page they came from (checked by code).
  Each one ran on its sketch screen through Krama's own executor, and the recorder and compiler accepted all of
  them. No guide was checked on a real device (see [Limits](#limits)).
- **The confidence label is right when code sets it, and wrong when the LLM does.** The LLM missed the version on
  the page ("Windows 11") or invented one ("2022 model"). Checking the user's model and version against the page
  text gave Android and Windows **High**, and both Samsung TV pages **Medium**, which is right: neither names a
  model year. Trello's help names no version, so it got Medium; a web app's current help should count as High.
- **Search works on the free tier only if it is kept lean.** Gemini's Google Search tool is not on the free key
  (429 on every call). Groq's `browser_search` found the official page **first in 4/4** tasks. With a prompt that
  lets it open pages, one call used up to 189k tokens, nearly all of a model's 200k-a-day budget. With "search
  once, don't open pages" it used 3–6k.
- **The hybrid works in one recording.** trello.com was recorded for real up to Atlassian's sign-in form. A
  "you sign in" step followed, then the sketch screens: 6/6 steps, no LLM call.
- **Two things in today's pipeline must change** before a sketch guide ships: the video's intro and outro say
  "Verified Tutorial" and "✓ Verified on …", and a workflow has no way to say it is a sketch.

---

## The pipeline tested

```
user: task + device (brand, model, version)
 └─ 1 LLM call  search: Groq gpt-oss + browser_search, "search once, don't open pages" → official URL
 └─ browser     Krama's browser opens the page, answers the consent banner, expands collapsed sections
 └─ 1 LLM call  draft: steps + a JSON description of each screen, each step quoting the page
 └─ code        checks: quotes on the page, model/version on the page → confidence; repair the draft
 └─ 1 LLM call  only if a step's target is on no screen: the same prompt plus the problems, once
 └─ code        draw each screen as sketch HTML (no script; labels escaped; real buttons and switches)
 └─ browser     replay the steps on the sketch pages (served from https://sketch.krama.invalid by route
                interception) with Krama's ActionExecutor while RRWebRecorder records: 0 LLM calls
 └─ existing    workflow → tutorial compiler → player / video exporter
```

## R1: finding and reading the official guide

**Search on the free tier** (`search.py`, 4 tasks):

| Search | Result | Cost |
|---|---|---|
| Gemini 2.5-flash + Google Search tool | 429 `RESOURCE_EXHAUSTED` on every call; the same call without the tool works | not on the free key |
| Groq `compound` models | not available to the key (404) | — |
| Groq `gpt-oss-120b` + `browser_search`, open prompt | first result official **4/4**; the answers named the right page | **4k–189k input tokens** (it opens pages); 5–33 s |
| Groq `gpt-oss-20b` + `browser_search`, **lean** prompt | first result official **4/4** | **3.0k–6.3k tokens**, 2.4–3.8 s |

The open-prompt run took `gpt-oss-120b` to its daily limit, which Groq's 429 gives as **200,000 tokens a day**.
It also **invented a fact**: it said Samsung's NZ page "explicitly lists 2022-and-newer TVs (Tizen 7.0+)", and
the page names no year at all.

The four pages (lean search): Samsung `samsung.com/us/support/answer/ANS10005241`, Google
`support.google.com/pixelphone/answer/2812516`, Microsoft `support.microsoft.com/…/set-a-default-printer-in-windows`,
Atlassian `support.atlassian.com/trello/docs/creating-a-new-board`.

**Reading the page in Krama's browser** (`fetch.py`): 5/5 opened, with no bot check and no consent click needed.
**3 of 4 makers hide the steps in collapsed sections**, so the visible text has no steps:

| Page | Visible text | After expanding | How |
|---|---|---|---|
| Microsoft | 945 chars | 2,254 | buttons with `aria-expanded=false` (5) |
| Google | 2,334 | 3,767 | `aria-expanded=false` (3) |
| Samsung (US / NZ) | 1,997 / 2,289 | 4,098 / 5,128 | an accordion without ARIA: a style that un-hides the article |
| Atlassian | 1,541 | 1,541 | nothing hidden |

**A model-specific search** for the 2022 TV (`search_model.py`, "QN90B 2022") found Samsung's support page for
that exact model. Its steps are in the model's **PDF manuals**, one more hop away. Both generic Samsung pages give
"Settings → General → Network". Whether a 2022 TV's menus differ is unverified, since we have no TV to check.

## R2: drafting and drawing

**One call writes the steps and the screens** (`draft.py`, schema `GuideDraft`): a device frame, 3–7 screens
(title, layout, items), and steps (screen, target label, action, instruction, a quote from the page, risky or
not). The page text goes in as an untrusted block (`untrusted_block`, AGENTS.md §4).

| | Prompt v1 | Prompt v2 (one screen per page, start screen first, visible labels, example names, no optional steps) |
|---|---|---|
| Steps quoting the page | 28/28 | 28/28 |
| Target on its screen | 27/28, but Windows put every step on one screen with invented labels ("Printers list", "Set as default button") | 24/28, with real screens (the misses: steps filed under the screen before or after) |
| Model or version quote that checks out | 0/5 | 1/5 (Android; the TV quote "2022 model" was invented and failed the check) |

**Checked and repaired by code** (`repair.py`): a label in both a screen's sidebar and its list stays in the
sidebar, and a step moves to the screen that has its target (1 step moved). **3 of 5 drafts** still had a target
on no screen ("Set as default", "General", "Settings"). **One re-ask** listing the problems fixed all 3, in
2.5–7 s each. After it, all 30 steps quote the page and every target is on its screen.

**The device frame must come from the user, not the LLM:** qwen drew the TV guide as a desktop window.

Per draft: 1.4k–2.5k tokens in, 0.6k–1.4k out; a re-ask 2.0k–3.9k in. The models used were the production Groq
chain (`gpt-oss-120b` → `qwen3.8-27b` → `gpt-oss-20b`), with 120b out for the day; `gpt-oss-20b` sometimes
returned invalid JSON for the longer v2 prompt and the chain moved on.

**Three ways to draw** (`render.py`, `raw.py`, the Windows printer screen):

| Way | Look | Elements found by role | Safety | Tokens per screen |
|---|---|---|---|---|
| **Code template from the JSON** | consistent sketch style, device frame, "your screen should look roughly like this" note | all (buttons, `role=switch` checkboxes, textboxes) | no script, every label escaped | **0** |
| LLM writes the HTML | plain, mixed fonts, no frame, no note | 4 | none found in this one, but it is LLM markup built from page text | ~1,100 |
| LLM writes an SVG | bare boxes | **0** (the recorder and executor can't use it) | as above | ~1,040 |

Screens: [`screens/`](assets/phase-8-vishwas-sketch-guides/screens/) (HTML and PNG per screen),
[`screens-raw/`](assets/phase-8-vishwas-sketch-guides/screens-raw/).

## R3: making the tutorial with today's pieces

`tutorial.py` serves the sketch pages from a made-up origin by route interception (nothing else leaves the
browser), records with `RRWebRecorder`, and runs each step with `ActionExecutor` by role and name, the way a
replay runs stored steps. Each target button is a `<form>` that opens the next screen, so the pages have no
script.

| Guide | Steps OK | Screens changed | rrweb events | Time | LLM calls |
|---|---|---|---|---|---|
| Windows printer | 5/5 | 3 | 50 | 8.0 s | 0 |
| Android hotspot | 4/4 | 3 | 42 | 7.8 s | 0 |
| Samsung TV (US page) | 8/8 | 6 | 73 | 11.9 s | 0 |
| Samsung TV (NZ page) | 9/9 | 7 | 82 | 13.7 s | 0 |
| Trello board | 4/4 | 1 | 36 | 6.9 s | 0 |

Before the repair and the re-ask, the same runs got 0/5, 4/8 and 3/7: `ambiguous_target` (a label twice) and
`target_not_found`. Once the executor "found" a missing button by a heading's text and clicked the heading, so on
sketch pages a target must match exactly, with no text or vision fallback.

- **Compiler** (`compile.mts`): **5/5 valid `TutorialSpec`s** (the compiler validates its output), a highlight
  and a cursor in every scene, 7–23 s long.
- **Video** (`packages/video-exporter`): the Android guide rendered to an 11.2 s MP4 in 2 min 42 s on the CPU,
  with highlight, cursor and caption on the sketch ([frame](assets/phase-8-vishwas-sketch-guides/tutorials/android/frame-6.png)).
  **Its outro says "✓ Verified on sketch guide"** ([frame](assets/phase-8-vishwas-sketch-guides/tutorials/android/frame-10.png))
  and its intro "Verified Tutorial": both come from the compositions whatever the workflow is.
- **Player:** not tried. It reads a stored workflow and its recording through the API, so it needs the run path
  below, not a script.

**The product path this points to:** a sketch guide is a run like a reverify. The draft's steps become an
approved plan (`PlannedStep`s with role and name), the executor runs them on the sketch origin, and the run
stores a workflow, so the compiler, player, video, translation and voices all work as today.

## R4: judging

| Guide | Source | Confidence (by code) | Label right? | Steps against the official page | Real device |
|---|---|---|---|---|---|
| Windows 11 default printer | Microsoft, names "Windows 11" | High | yes | match: Settings → Bluetooth & devices → Printers & scanners → turn off "Let Windows manage…" → printer → Set as default | **checked by the owner (below)**: path and labels right, two layout differences |
| Android 14 hotspot (Pixel) | Google Pixel help, "Android 14 and up" | High | yes for a Pixel; for another brand (Samsung's One UI) it should be Medium | match | not checked |
| Samsung TV 2022 Wi‑Fi (US page) | Samsung, no model year | Medium | yes | match | no TV |
| Samsung TV 2022 Wi‑Fi (NZ page) | Samsung, no model year | Medium | yes | match | no TV |
| Trello: create a board | Atlassian help, no version | Medium | should be High (a web app has one current version) | match, but stops before the final "Create" (the help doesn't list it) | — |

**Windows, on the real device** (Vishwas's laptop, Windows 11, 2026-12-02; screenshots not committed because
they show the account):

- Settings → Bluetooth & devices → Printers & scanners: the printer list, then **Printer preferences** with
  "Let Windows manage my default printer" (On). Path and labels match the guide.
- A printer's own page (title: the printer's name) shows **no "Set as default"** while that toggle is On, which
  is why the guide turns it off first. The order is right; the button itself wasn't seen in this check.
- The sketch differs in layout: it draws the toggle *above* the printer list (it is below it), and it titles the
  last screen "Printers & scanners" (it is the printer's own page). Both are "approximate" differences that the
  note on every screen allows, and a better prompt can fix them: "keep the guide's order on a screen; a page
  opened from a list item is titled with that item".

**Cost per guide:** 2–3 LLM calls (1 search, 1 draft, sometimes 1 re-ask), about 6k–14k Groq tokens, and under a
minute in all (search 2–4 s, page 5–19 s, draft 2–18 s, recording 7–14 s), plus 2–3 min for a video on the CPU.
At ~10k tokens a guide, one Groq model's daily budget covers about 20 guides. Gemini isn't needed, but without a
Groq key there is no search.

## R5: the hybrid (sign-in wall, then sketch)

`hybrid.py`: one browser and one recording. trello.com → "Log in" (real, 1 step) → Atlassian's sign-in form. That
form is **blank for several seconds** (a late-rendering app), so the hand-over waits for a sign-in field. Then
comes one step done by the user ("Sign in to your Trello account. From here on the screens are a sketch."),
stored as `performed_by: human` like a takeover step (ADR 0008), with no element. The Trello sketch screens
follow. **6/6 steps, 206 rrweb events, 50 s, 0 LLM calls**, and nothing was typed into the form.

## Findings that change the plan

1. **Draw by code from a JSON description of each screen**, never from LLM markup: cheaper, consistent, and
   safe, and its controls can be found by role and name.
2. **Record by replaying the draft's steps, not with the step agent**: no LLM call, and today's run, verify,
   store, compile and export path does the rest.
3. **Confidence is set by code** from the source's domain and the user's model and version found in the page
   text. The LLM's own claims about coverage were wrong twice.
4. **Lean search only**: one search, and Krama's browser opens the chosen page. Letting the search tool open
   pages costs up to 30× more.
5. **Read the page with its collapsed sections opened**: three of four makers hide the steps.
6. **Check, repair, re-ask once, then refuse**: a target on no screen means a guide that can't be followed.
7. **"Verified" is written into the video's cards**: sketch guides need their own wording there and in the player.
8. **The device kind comes from the user's request**, as do brand, model and version.
9. **On sketch pages the executor matches exactly**: no text or vision fallback.
10. **The handwriting font is a system font here** ("Segoe Print" on Windows); a Linux container needs one bundled.

## Limits

- **One real-device check only**: the owner checked the Windows guide (R4). UI Automation from the tool's session
  couldn't reach the desktop, and there is no TV or Android phone here, so the others are judged against the
  official pages only.
- The player was not tried (needs the run path). The video was rendered for one guide.
- Five guides, one per kind of device, English only. PDF manuals were not read. Gemini wasn't tried as the drafter
  (its free tier is about 3 tasks a day).
- `gpt-oss-120b` was out of its daily tokens for most of the spike (the open-prompt search), so most drafts came
  from `qwen3.8-27b` and `gpt-oss-20b`.

Proposed decisions: [`phase-8-decisions-alignment.md`](phase-8-decisions-alignment.md).
