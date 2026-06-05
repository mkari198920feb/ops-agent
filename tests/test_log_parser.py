"""Tests for log parsing."""

from __future__ import annotations

import io
import json

from ops_agent.tools.log_parser import parse_line, parse_stream, summarize


class TestParseLineJson:
    def test_json_with_standard_fields(self):
        line = json.dumps({"level": "error", "message": "connection refused", "ts": "2024-03-01T10:00:00Z"})
        parsed = parse_line(line)
        assert parsed.level == "ERROR"
        assert parsed.message == "connection refused"
        assert parsed.timestamp == "2024-03-01T10:00:00Z"

    def test_json_severity_field(self):
        line = json.dumps({"severity": "warn", "msg": "slow query"})
        parsed = parse_line(line)
        assert parsed.level == "WARN"

    def test_json_unknown_level_passthrough(self):
        line = json.dumps({"level": "NOTICE", "message": "something"})
        parsed = parse_line(line)
        assert parsed.level == "NOTICE"


class TestParseLineLogfmt:
    def test_basic_logfmt(self):
        line = 'level=info msg="request complete" duration=120ms'
        parsed = parse_line(line)
        assert parsed.level == "INFO"
        assert "request complete" in parsed.message

    def test_logfmt_warn(self):
        line = 'ts=2024-01-01 level=warn msg="disk usage high"'
        parsed = parse_line(line)
        assert parsed.level == "WARN"


class TestFallbackParse:
    def test_unstructured_with_level_keyword(self):
        line = "2024-01-01 10:00:00 ERROR something went wrong"
        parsed = parse_line(line)
        assert parsed.level == "ERROR"

    def test_unstructured_no_level(self):
        line = "nothing special here just some text"
        parsed = parse_line(line)
        assert parsed.level == "INFO"  # default fallback


class TestParseStream:
    def test_parses_mixed_lines(self):
        raw = "\n".join([
            json.dumps({"level": "info", "msg": "started"}),
            json.dumps({"level": "error", "msg": "failed"}),
            'level=warn msg="high memory"',
            "plain text log line",
        ])
        stream = io.StringIO(raw)
        lines = parse_stream(stream)
        assert len(lines) == 4

    def test_max_lines_respected(self):
        raw = "\n".join([json.dumps({"level": "info", "msg": f"line {i}"}) for i in range(100)])
        stream = io.StringIO(raw)
        lines = parse_stream(stream, max_lines=10)
        assert len(lines) == 10


class TestSummarize:
    def test_level_counts(self):
        raw = io.StringIO("\n".join([
            json.dumps({"level": "error", "msg": "err1"}),
            json.dumps({"level": "error", "msg": "err2"}),
            json.dumps({"level": "info", "msg": "ok"}),
        ]))
        lines = parse_stream(raw)
        summary = summarize(lines)
        assert summary.level_counts.get("ERROR", 0) == 2
        assert summary.level_counts.get("INFO", 0) == 1
        assert summary.total_lines == 3

    def test_error_lines_collected(self):
        raw = io.StringIO(json.dumps({"level": "fatal", "msg": "oom killer hit"}) + "\n")
        lines = parse_stream(raw)
        summary = summarize(lines)
        assert any("oom killer" in e for e in summary.error_lines)

    def test_stacktrace_detection(self):
        raw = io.StringIO("Traceback (most recent call last):\n  File foo.py\n")
        lines = parse_stream(raw)
        summary = summarize(lines)
        assert summary.has_stacktraces is True
