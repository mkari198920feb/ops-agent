"""
Incident timeline summarizer.

Takes a raw incident timeline (copy-pasted from Slack, PagerDuty, etc.)
and produces a structured summary via Claude.

Intentionally simple — no fancy parsing, just clean prompting.
"""

from __future__ import annotations

import anthropic

from ops_agent.config import settings


_SYSTEM = """\
You are an experienced SRE helping write a concise post-incident summary.
Given a raw incident timeline (could be Slack logs, PagerDuty notes, or free-form text),
produce a structured summary in this exact format:

## Summary
[2-3 sentence description of what happened, impact, and resolution]

## Timeline
[bullet list of key events with timestamps if available, in chronological order]

## Root Cause
[what actually caused the incident — be specific, not vague]

## Impact
- Duration: [total incident duration]
- Services affected: [list]
- User impact: [describe]

## Action Items
[bullet list of concrete follow-up tasks with owners if mentioned]

Be direct. Avoid filler phrases like "it's important to note that" or "it was determined that".
If information is missing or unclear, say so explicitly rather than guessing.
"""


def summarize_incident(raw_timeline: str, model: str | None = None) -> str:
    """
    Summarize an incident timeline using Claude.

    Args:
        raw_timeline: Raw text of the incident (Slack thread, PD notes, etc.)
        model: Override the default model (useful for testing with haiku)

    Returns:
        Formatted markdown string with the structured summary.
    """
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    used_model = model or settings.anthropic_model

    resp = client.messages.create(
        model=used_model,
        max_tokens=1500,
        system=_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": f"Here is the incident timeline:\n\n{raw_timeline}",
            }
        ],
    )

    return resp.content[0].text
