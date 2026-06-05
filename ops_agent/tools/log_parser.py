"""
Log parsing helpers for the agent.

Handles JSON/logfmt/unstructured logs. Returns normalized dicts
that the agent can reason over without needing to parse raw text.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TextIO


# common severity words → normalized level
_LEVEL_MAP = {
    "emerg": "FATAL", "emergency": "FATAL",
    "fatal": "FATAL", "crit": "FATAL", "critical": "FATAL",
    "err": "ERROR", "error": "ERROR",
    "warn": "WARN", "warning": "WARN",
    "info": "INFO", "information": "INFO",
    "debug": "DEBUG", "trace": "DEBUG",
}

_LEVEL_RE = re.compile(
    r"\b(emerg|emergency|fatal|crit(?:ical)?|err(?:or)?|warn(?:ing)?|info(?:rmation)?|debug|trace)\b",
    re.IGNORECASE,
)


@dataclass
class LogLine:
    raw: str
    level: str = "UNKNOWN"
    timestamp: str = ""
    message: str = ""
    fields: dict = field(default_factory=dict)


def _try_json(line: str) -> LogLine | None:
    try:
        data = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    # common field names for level and timestamp across different log libs
    level_keys = ("level", "severity", "lvl", "log_level")
    ts_keys = ("timestamp", "ts", "time", "@timestamp", "datetime")
    msg_keys = ("message", "msg", "log", "body")

    raw_level = ""
    for k in level_keys:
        if k in data:
            raw_level = str(data[k])
            break

    timestamp = ""
    for k in ts_keys:
        if k in data:
            timestamp = str(data[k])
            break

    message = ""
    for k in msg_keys:
        if k in data:
            message = str(data[k])
            break

    if not message:
        message = line[:200]

    level = _LEVEL_MAP.get(raw_level.lower(), raw_level.upper() or "INFO")

    return LogLine(
        raw=line,
        level=level,
        timestamp=timestamp,
        message=message,
        fields={k: v for k, v in data.items()},
    )


def _try_logfmt(line: str) -> LogLine | None:
    """Rudimentary logfmt parser — key=value or key="value with spaces"."""
    pattern = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')
    matches = pattern.findall(line)
    if not matches:
        return None

    fields = {}
    for k, v in matches:
        fields[k] = v.strip('"')

    if not fields:
        return None

    level_keys = ("level", "severity", "lvl")
    ts_keys = ("ts", "time", "timestamp")
    msg_keys = ("msg", "message", "log")

    raw_level = next((fields[k] for k in level_keys if k in fields), "")
    timestamp = next((fields[k] for k in ts_keys if k in fields), "")
    message = next((fields[k] for k in msg_keys if k in fields), line[:200])

    level = _LEVEL_MAP.get(raw_level.lower(), raw_level.upper() or "INFO")

    return LogLine(raw=line, level=level, timestamp=timestamp, message=message, fields=fields)


def _fallback_parse(line: str) -> LogLine:
    """Best-effort parse for unstructured log lines."""
    m = _LEVEL_RE.search(line)
    level = _LEVEL_MAP.get(m.group(1).lower(), "INFO") if m else "INFO"
    return LogLine(raw=line, level=level, message=line.strip())


def parse_line(line: str) -> LogLine:
    line = line.rstrip("\n")
    if not line.strip():
        return LogLine(raw=line, level="UNKNOWN", message="")
    return _try_json(line) or _try_logfmt(line) or _fallback_parse(line)


def parse_stream(stream: TextIO, max_lines: int = 5000) -> list[LogLine]:
    lines = []
    for i, raw in enumerate(stream):
        if i >= max_lines:
            break
        parsed = parse_line(raw)
        if parsed.message:
            lines.append(parsed)
    return lines


@dataclass
class LogSummary:
    total_lines: int
    level_counts: dict[str, int]
    error_lines: list[str]        # first N error/fatal messages
    top_messages: list[tuple[str, int]]  # (message_prefix, count), most common
    has_stacktraces: bool
    parse_format: str             # json / logfmt / mixed / unstructured


def summarize(log_lines: list[LogLine], top_n: int = 10, max_errors: int = 20) -> LogSummary:
    """
    Produce a structured summary of parsed log lines.
    This gets passed to Claude as context for the log analysis tool call.
    """
    level_counts: Counter = Counter()
    error_lines: list[str] = []
    message_prefixes: Counter = Counter()
    stacktrace_markers = ("Traceback", "Exception", "at com.", "at org.", "java.lang", "goroutine ")
    has_stacktraces = False
    format_votes: Counter = Counter()

    for ll in log_lines:
        level_counts[ll.level] += 1

        if ll.level in ("ERROR", "FATAL", "WARN") and len(error_lines) < max_errors:
            error_lines.append(ll.message[:300])

        # bucket messages by first ~60 chars (strips variable parts like IDs)
        prefix = re.sub(r"[0-9a-f]{8,}", "<id>", ll.message[:60])
        message_prefixes[prefix] += 1

        if any(marker in ll.raw for marker in stacktrace_markers):
            has_stacktraces = True

        if ll.fields:
            format_votes["json/logfmt"] += 1
        else:
            format_votes["unstructured"] += 1

    top_format = format_votes.most_common(1)[0][0] if format_votes else "unstructured"

    return LogSummary(
        total_lines=len(log_lines),
        level_counts=dict(level_counts),
        error_lines=error_lines,
        top_messages=message_prefixes.most_common(top_n),
        has_stacktraces=has_stacktraces,
        parse_format=top_format,
    )


def load_log_file(path: Path | str) -> list[LogLine]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Log file not found: {path}")
    with p.open() as f:
        return parse_stream(f)
