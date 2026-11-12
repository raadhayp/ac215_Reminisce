"""Logs are one JSON object per line with the agreed fields."""

import json
import logging

import pytest

from reminisce_common.logging import JsonFormatter, log, log_step, setup_logging


def _capture(logger):
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logger.addHandler(handler)
    return records


def test_json_line_has_all_fields():
    record = logging.LogRecord("svc", logging.INFO, __file__, 1, "hello", None, None)
    record.fields = {"run_id": "r1", "item_id": "i1", "extra_key": 3}
    line = json.loads(JsonFormatter("svc").format(record))
    for field in (
        "ts",
        "level",
        "service",
        "run_id",
        "item_id",
        "step",
        "duration_ms",
        "model",
        "msg",
    ):
        assert field in line
    assert line["service"] == "svc" and line["extra_key"] == 3


def test_log_step_records_duration_and_failure(tmp_path):
    logger = setup_logging("test-svc", tmp_path)
    records = _capture(logger)
    with log_step(logger, "embed", item_id="x") as extra:
        extra["model"] = "m"
    assert records[-1].fields["duration_ms"] >= 0
    assert records[-1].fields["model"] == "m"
    with pytest.raises(RuntimeError), log_step(logger, "boom"):
        raise RuntimeError("bad")
    assert records[-1].levelno == logging.ERROR
    log(logger, "plain", step="s")
    assert (tmp_path / "test-svc.jsonl").exists()


def test_cloud_logging_fields_present():
    record = logging.LogRecord("svc", logging.WARNING, __file__, 1, "careful", None, None)
    line = json.loads(JsonFormatter("svc").format(record))
    assert line["severity"] == "WARNING" and line["message"] == "careful" == line["msg"]


def test_trace_field(monkeypatch):
    from reminisce_common.http_logging import trace_field

    monkeypatch.setenv("GCP_PROJECT", "proj")
    assert trace_field("abc123/456;o=1") == {
        "logging.googleapis.com/trace": "projects/proj/traces/abc123"
    }
    assert trace_field(None) == {}
    monkeypatch.delenv("GCP_PROJECT")
    assert trace_field("abc/1") == {}
