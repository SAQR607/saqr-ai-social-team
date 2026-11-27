from __future__ import annotations

import json

from saqr_team.cli import main


def _payload(out: str) -> dict:
    """CLI logs are single-line JSON events; decode the pretty-printed report."""
    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if line == "{")
    return json.loads("\n".join(lines[start:]))


def test_mode_switch(db, capsys):
    assert main(["mode", "B"]) == 0
    assert db.get_setting("publish_mode") == "B"
    assert main(["mode", "X"]) == 2
    capsys.readouterr()


def test_status_prints_arabic_content(db, capsys):
    assert main(["migrate"]) == 0
    assert main(["plan-sample"]) == 0
    assert main(["status"]) == 0
    payload = _payload(capsys.readouterr().out)
    assert payload["content_by_status"]
    assert payload["publish_mode"] in {"A", "B", "C"}
    assert payload["upcoming"][0]["topic"]  # Arabic survived the console encoding


def test_health_fails_without_an_llm_provider(db, monkeypatch, capsys):
    import saqr_team.cli as cli
    from saqr_team.config import Config

    monkeypatch.delenv("LLM_GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(cli, "config", Config())
    assert main(["health"]) == 1
    assert _payload(capsys.readouterr().out)["components"]["llm"] is False


def test_task_run_exit_code(db, capsys):
    assert main(["migrate"]) == 0
    assert main(["task-add", "health_check"]) == 0
    capsys.readouterr()
    assert main(["task-run"]) == 0
    assert _payload(capsys.readouterr().out)["done"] == 1
