"""Sketch guides (ADR 0015): a guide for a device or program Krama's browser can't open, drawn from the
maker's official help page and recorded on code-drawn sketch screens.

- `search`: one lean web search for the official page (Groq `browser_search`), behind `GuideSearch`
- `official`: which hosts count as the maker's own
- `reader`: the page's text, read in Krama's own browser with collapsed sections opened
- `draft`: one LLM call for a `GuideDraft`, then code checks, a repair, one re-ask and the confidence level
- `sketch`: the screens drawn as HTML by code, and the plan steps that run on them
- `maker`: all of the above for one `GuideRequest`
"""
