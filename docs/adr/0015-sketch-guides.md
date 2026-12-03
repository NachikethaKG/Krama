# 0015 — Sketch guides: drawn screens for tasks Krama can't open, kept apart from verified tutorials

- **Status:** accepted
- **Deciders:** Vishwas (2026-12-02), also for Nachiketha's areas while he is away
- **Issues:** #499 (epic), #500 (spike). Research: [spike](../research/phase-8-vishwas-sketch-guides-spike.md),
  [decisions](../research/phase-8-decisions-alignment.md)

## Context
Many "how do I…" tasks happen on a TV, a phone, a desktop program, or the signed-in part of a site whose user won't
sign in through Krama (ADR 0012). Krama's browser can't reach these, so today it can only refuse. The spike showed
that a maker's official help page can become a followable guide with 2–3 free-tier LLM calls. It also showed what
can go wrong:

- LLM-written markup was plain, inconsistent and unusable by the recorder.
- The LLM's claims about which model a page covers were wrong twice.
- Search tools that open pages can use a day's tokens in one call.
- The video says "Verified" for anything it renders.

## Decision
1. **A sketch guide is a workflow of its own kind.**
   - Workflows get `kind: verified | sketch | hybrid` (default `verified`), plus `confidence_level: high | medium`
     and `sources` (the pages the steps come from). Each step can be marked `sketch`.
   - A sketch or hybrid workflow never gets the verified badge or counts as verified.
   - It can't be reverified, drift-checked, self-healed or run with "do it for me".
2. **Steps come from one official source, found by a lean search.**
   - Groq `browser_search` runs behind a `GuideSearch` port: one search, no pages opened by the tool.
   - The page is opened in Krama's own browser under the usual rules: consent per ADR 0013, CAPTCHA pauses per
     ADR 0008. Collapsed sections are expanded, and the text is passed as untrusted data.
   - "Official" means a host on the maker's domain, from a table kept in code, or the web app's own domain.
3. **One LLM call writes a structured draft:** screens described as data, and steps that quote the page.
   - Code checks it: every quote is on the page, and every target is on its screen. Code repairs what it can.
   - One re-ask lists the remaining problems. If it is still wrong, there is no sketch; the user gets a text answer
     with the source.
4. **Confidence is set by code, never by the LLM.**
   - High: an official page that names the user's model, year or version, or a web app's own current help.
   - Medium: official, without that.
   - Otherwise no sketch in Phase 8.
5. **Code draws the screens** from the draft:
   - one sketch style per device kind (the kind comes from the user's request);
   - real controls with accessible names, no script, every label escaped;
   - an "approximate" note in every frame;
   - a bundled OFL handwriting font.
6. **The tutorial is recorded like a reverify, with no LLM call.**
   - The draft's steps become an approved plan.
   - The executor runs it on the guide's pages, served from the reserved origin `https://sketch.krama.invalid` by
     Playwright route interception. Every other request from that run is blocked.
   - Targets match by exact role and name only.
   - The run stores the workflow, so the compiler, player, video, translation and voices work unchanged, except
     for their wording (point 7).
7. **The wording follows the kind.** No "Verified" card or badge for a sketch. "Sketch guide · based on <source>"
   and the approximate notice. In a hybrid, the hand-over step (`performed_by: human`, as in ADR 0008) marks where
   the real recording ends.
8. **The same refusals apply.** Banking, payments, government identity and health are refused for the device or
   app named, before any search (ADR 0012). Risky steps get the usual warning.

## Alternatives considered
- **The LLM writes each screen's HTML or SVG.** It cost ~1k tokens a screen, looked inconsistent, and puts
  LLM-written markup from untrusted text into a page. The SVG had no element the recorder could use.
- **The step agent "uses" the sketch pages.** That costs LLM calls for steps that are already known.
- **Gemini's Google Search tool.** It isn't available on the free key (429 on every call). Keyed search APIs (Tavily,
  Brave) would mean another sign-up; they stay a fallback.
- **A new workflow `status` for sketches.** Status keeps its lifecycle meaning; the kind is a separate fact.
- **Showing Low-confidence sketches.** A confident drawing of an unsourced path is worse than a text answer.

## Consequences
- Krama answers device and app questions with a guide instead of a refusal, at about 10k Groq tokens a guide.
  Sketch guides need `GROQ_API_KEY`; without it the option is hidden.
- The contracts change (`kind`, `confidence_level`, `sources`, step `sketch`, a guide request).
- Every place that treats a workflow as verified must check `kind`: badges, metrics, reverify, do-it, drift and
  validation, and the video's intro and outro.
- TV guides are mostly Medium until model PDF manuals are read (a follow-up).
- The executor gets an exact-match mode for the sketch origin.
