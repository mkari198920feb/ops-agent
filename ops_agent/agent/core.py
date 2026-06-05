"""
Main agent loop.

Uses Claude's tool_use to dispatch to local Python functions.
No langchain, no external orchestration — just the raw API and a dispatch dict.

The agentic loop:
  1. Send user message + conversation history to Claude
  2. If Claude returns tool_use blocks, execute them locally
  3. Send tool results back as tool_result blocks
  4. Repeat until Claude returns a plain text response

Conversation history is kept in memory (list of dicts) — no persistence yet.
"""

from __future__ import annotations

import json
from typing import Any

import anthropic

from ops_agent.agent.prompts import SYSTEM_PROMPT, TOOLS
from ops_agent.config import settings
from ops_agent.rag.store import VectorStore
from ops_agent.tools.slo import calculate_burn_rate, error_budget_remaining
from ops_agent.tools.summarizer import summarize_incident


class OpsAgent:
    def __init__(self, vector_store: VectorStore | None = None) -> None:
        settings.validate_key()
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self._store = vector_store or VectorStore()
        self._history: list[dict] = []

        # tool name → callable
        self._dispatch: dict[str, Any] = {
            "search_runbooks": self._search_runbooks,
            "calculate_burn_rate": self._calculate_burn_rate,
            "error_budget_remaining": self._error_budget_remaining,
            "summarize_incident": self._summarize_incident,
        }

    # ------------------------------------------------------------------
    # Tool implementations
    # ------------------------------------------------------------------

    def _search_runbooks(self, query: str, n_results: int = 5) -> str:
        hits = self._store.query(query, n_results=n_results)
        if not hits:
            return "No relevant runbook content found for that query."

        parts = []
        for i, hit in enumerate(hits, 1):
            src = hit["source"].split("/")[-1] if hit["source"] else "unknown"
            heading = f" › {hit['heading']}" if hit["heading"] else ""
            parts.append(f"[{i}] **{src}{heading}** (similarity: {1 - hit['distance']:.2f})\n{hit['text']}")

        return "\n\n---\n\n".join(parts)

    def _calculate_burn_rate(
        self,
        error_rate_pct: float,
        slo_target_pct: float = 99.9,
        window_hours: float = 1.0,
        total_budget_hours: float = 720,
    ) -> str:
        result = calculate_burn_rate(
            error_rate_pct=error_rate_pct,
            slo_target_pct=slo_target_pct,
            window_hours=window_hours,
            total_budget_hours=total_budget_hours,
        )
        return result.summary()

    def _error_budget_remaining(
        self,
        slo_target_pct: float,
        total_requests: int,
        failed_requests: int,
        window_days: int = 30,
    ) -> str:
        result = error_budget_remaining(
            slo_target_pct=slo_target_pct,
            total_requests=total_requests,
            failed_requests=failed_requests,
            window_days=window_days,
        )
        lines = [f"{k}: {v}" for k, v in result.items()]
        return "\n".join(lines)

    def _summarize_incident(self, raw_timeline: str) -> str:
        return summarize_incident(raw_timeline)

    # ------------------------------------------------------------------
    # Tool dispatch
    # ------------------------------------------------------------------

    def _run_tool(self, tool_name: str, tool_input: dict) -> str:
        fn = self._dispatch.get(tool_name)
        if fn is None:
            return f"Unknown tool: {tool_name}"
        try:
            return fn(**tool_input)
        except Exception as e:
            return f"Tool error ({tool_name}): {e}"

    # ------------------------------------------------------------------
    # Agentic loop
    # ------------------------------------------------------------------

    def chat(self, user_message: str) -> str:
        """
        Send a message and get a response. Handles the full tool_use loop internally.
        Mutates self._history.
        """
        self._history.append({"role": "user", "content": user_message})

        while True:
            response = self._client.messages.create(
                model=settings.anthropic_model,
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=self._history,
            )

            # collect tool_use blocks (there can be multiple)
            tool_use_blocks = [b for b in response.content if b.type == "tool_use"]
            text_blocks = [b for b in response.content if b.type == "text"]

            # add assistant turn to history (full content list)
            self._history.append({
                "role": "assistant",
                "content": [b.model_dump() for b in response.content],
            })

            if not tool_use_blocks:
                # no tools called — we're done
                return "\n".join(b.text for b in text_blocks)

            # execute each tool and build tool_result blocks
            tool_results = []
            for tu in tool_use_blocks:
                result_text = self._run_tool(tu.name, tu.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu.id,
                    "content": result_text,
                })

            self._history.append({"role": "user", "content": tool_results})
            # loop back — Claude will now incorporate the tool results

    def reset(self) -> None:
        """Clear conversation history."""
        self._history.clear()

    @property
    def turn_count(self) -> int:
        return len([m for m in self._history if m["role"] == "user"])
