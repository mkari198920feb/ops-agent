"""
System prompts and tool definitions for the ops-agent.

Keeping these in one place so they're easy to iterate on.
The tool schemas match Claude's tool_use format exactly.
"""

from __future__ import annotations


SYSTEM_PROMPT = """\
You are ops-agent, a technical assistant for SRE and DevOps engineers.
You have access to the user's runbook documentation (via RAG) and a set of
calculation tools for SLO math and log analysis.

Ground rules:
- Be specific and technical. This audience knows their infra.
- Don't hedge excessively. If you don't know, say so clearly and move on.
- When citing runbook content, mention the source file so the user can verify.
- For SLO/error budget questions, use the calculate_burn_rate or error_budget_remaining
  tools rather than doing mental math.
- For log analysis, use the analyze_logs tool to get structured data first.
- For incident timelines, use the summarize_incident tool.
- Prefer short, dense responses over long padded ones.

You are running in a terminal. Markdown formatting is fine.
"""


# Tool definitions for the Anthropic API
TOOLS = [
    {
        "name": "search_runbooks",
        "description": (
            "Search the indexed runbook/documentation store for content relevant to a query. "
            "Use this whenever the user asks about procedures, known issues, or anything that "
            "might be documented in their runbooks. Returns relevant text snippets with source paths."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language search query",
                },
                "n_results": {
                    "type": "integer",
                    "description": "Number of chunks to retrieve (default 5)",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "calculate_burn_rate",
        "description": (
            "Calculate SLO error budget burn rate given an observed error rate. "
            "Returns burn rate multiplier, time to budget exhaustion, and whether "
            "Google SRE-style multi-window alerts would fire."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "error_rate_pct": {
                    "type": "number",
                    "description": "Observed error rate as a percentage (e.g. 2.0 for 2%)",
                },
                "slo_target_pct": {
                    "type": "number",
                    "description": "SLO target percentage (default 99.9)",
                    "default": 99.9,
                },
                "window_hours": {
                    "type": "number",
                    "description": "Observation window in hours (default 1.0)",
                    "default": 1.0,
                },
                "total_budget_hours": {
                    "type": "number",
                    "description": "Total error budget window in hours (default 720 = 30 days)",
                    "default": 720,
                },
            },
            "required": ["error_rate_pct"],
        },
    },
    {
        "name": "error_budget_remaining",
        "description": (
            "Calculate remaining error budget given actual request/failure counts. "
            "Useful when you have Prometheus counters or exact request counts."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slo_target_pct": {"type": "number", "description": "SLO target percentage"},
                "total_requests": {"type": "integer", "description": "Total request count"},
                "failed_requests": {"type": "integer", "description": "Failed request count"},
                "window_days": {
                    "type": "integer",
                    "description": "Rolling window in days (default 30)",
                    "default": 30,
                },
            },
            "required": ["slo_target_pct", "total_requests", "failed_requests"],
        },
    },
    {
        "name": "summarize_incident",
        "description": (
            "Produce a structured incident summary from a raw timeline. "
            "Pass in copy-pasted Slack thread, PagerDuty notes, or any free-form incident text."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "raw_timeline": {
                    "type": "string",
                    "description": "Raw incident timeline text",
                },
            },
            "required": ["raw_timeline"],
        },
    },
]
