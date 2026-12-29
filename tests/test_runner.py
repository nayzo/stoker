import json
import os
from pathlib import Path

import pytest

from stoker import runner
from stoker.catalog import ModelInfo
from stoker.config import load_config
from stoker.selection import Choice

PRO = ModelInfo("vendor-6.2-pro", "pro", (6, 2), 2.0, 10.0, True, 900000)
FAKES = Path(__file__).parent / "fakes"


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", f"{FAKES}:{__import__('os').environ['PATH']}")
    args = tmp_path / "args.json"
    monkeypatch.setenv("FAKE_OPENCODE_ARGS", str(args))
    return args


def request(tmp_path, **kw):
    defaults = dict(mode="review", project_dir=tmp_path, brief="Check a.py", title="Check A", profile="review",
                    choice=Choice(PRO.id, "high", "selector", PRO), config=load_config(None), attachments=[],
                    session=None, timeout=60)
    defaults.update(kw)
    return runner.RunRequest(**defaults)


def test_ok_run_records_everything(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "ok")
    run_dir = runner.new_run_dir("Check A")
    result = runner.run(request(tmp_path, project_context="Use pytest."), run_dir)
    assert result.status == "ok" and result.session_id == "ses_fake"
    assert result.tokens == {"input": 1000, "output": 200, "reasoning": 100, "cache_read": 50, "cache_write": 0}
    assert result.cost == pytest.approx((1050 * 2.0 + 300 * 10.0) / 1e6)
    assert "All good." in (run_dir / "result.md").read_text()
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta["status"] == "ok" and meta["model"] == "vendor-6.2-pro"
    live = (run_dir / "live.log").read_text()
    assert "read: /repo/a.py" in live and "delegate finished: ok" in live
    sent = json.loads(fake.read_text())
    assert sent["disable"] == "1"
    assert sent["argv"][:4] == ["run", "--agent", "stoker-review", "--model"]
    brief = (run_dir / "brief.md").read_text()
    assert "Use pytest." in brief and "Check a.py" in brief
    assert sent["argv"][sent["argv"].index("--file") + 1] == str(run_dir / "brief.md")


def test_a_new_run_folder_survives_a_machine_crash(monkeypatch):
    # Without its folder, the reservation of a run cut short is dropped, and its spend with it.
    synced, real = [], os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(os.fstat(fd).st_ino), real(fd))[1])
    run_dir = runner.new_run_dir()
    assert run_dir.parent.stat().st_ino in synced


def test_final_record_survives_a_machine_crash(fake, tmp_path, monkeypatch):
    # Without a sync, a crash just after the run leaves an empty meta.json: its spend would be counted nowhere.
    monkeypatch.setenv("FAKE_OPENCODE", "ok")
    synced = set()
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.add(os.fstat(fd).st_ino), real(fd))[1])
    run_dir = runner.new_run_dir("t")
    runner.run(request(tmp_path), run_dir)
    assert (run_dir / "meta.json").stat().st_ino in synced


def test_session_and_attachments_passed(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "ok")
    note = tmp_path / "note.md"
    note.write_text("x")
    runner.run(request(tmp_path, session="ses_prev", attachments=[note]), runner.new_run_dir("t"))
    argv = json.loads(fake.read_text())["argv"]
    assert argv[argv.index("--session") + 1] == "ses_prev"
    assert str(note) in argv


def test_failure_reported(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "error")
    run_dir = runner.new_run_dir("t")
    assert runner.run(request(tmp_path), run_dir).status == "error"
    assert "boom" in (run_dir / "live.log").read_text()


def test_stalled_when_no_event(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "silent")
    monkeypatch.setattr(runner, "STARTUP_TIMEOUT_S", 1)
    monkeypatch.setattr(runner, "STOP_GRACE_S", 2)
    assert runner.run(request(tmp_path), runner.new_run_dir("t")).status == "stalled"


def test_a_group_that_refuses_the_signal_does_not_lose_the_run(fake, tmp_path, monkeypatch):
    """macOS answers "not permitted" instead of "no such process" for a group that holds only ended processes."""
    monkeypatch.setenv("FAKE_OPENCODE", "big")
    kill, refused = os.killpg, []

    def macos(group, sig):
        try:
            kill(group, sig)
        except ProcessLookupError:
            pass
        refused.append(sig)
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(runner.os, "killpg", macos)
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path, max_tokens=2000), run_dir)
    assert refused and result.status == "budget" and result.recorded and (run_dir / "result.md").exists()
    assert json.loads((run_dir / "meta.json").read_text())["status"] == "budget"


def test_token_cap_stops_run(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "big")
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path, max_tokens=2000), run_dir)
    assert result.status == "budget"
    assert json.loads((run_dir / "meta.json").read_text())["status"] == "budget"


def test_key_never_written_even_if_opencode_prints_it(fake, tmp_path, monkeypatch, capsys):
    from stoker import paths
    secret = "sk-sentinel-runner-9999"
    monkeypatch.setenv("STOKER_TEST_KEY", secret)
    monkeypatch.setenv("FAKE_OPENCODE", "leak")
    cfg = paths.config_dir() / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text('[provider]\nbase_url = "https://gateway.example.test"\nkey_env = "STOKER_TEST_KEY"\n')
    run_dir = runner.new_run_dir("t")
    runner.run(request(tmp_path, config=load_config(None)), run_dir)
    for path in run_dir.iterdir():
        assert secret not in path.read_text(), path.name
    assert secret not in capsys.readouterr().out
    assert "***" in (run_dir / "stderr.log").read_text()


def test_no_part_of_the_key_survives_the_cuts_of_the_live_log(fake, tmp_path, monkeypatch, capsys):
    from stoker import paths
    secret = "sk-sentinel-cut-" + "0123456789abcdef" * 3
    monkeypatch.setenv("STOKER_TEST_KEY", secret)
    monkeypatch.setenv("FAKE_OPENCODE", "leak-cut")
    cfg = paths.config_dir() / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text('[provider]\nbase_url = "https://gateway.example.test"\nkey_env = "STOKER_TEST_KEY"\n')
    run_dir = runner.new_run_dir("t")
    runner.run(request(tmp_path, config=load_config(None)), run_dir)
    prefix = secret[:14]
    for path in run_dir.iterdir():
        assert prefix not in path.read_text(), path.name
    assert prefix not in capsys.readouterr().out


def test_a_key_escaped_in_the_json_is_masked_once_decoded(fake, tmp_path, monkeypatch, capsys):
    from stoker import paths
    secret = "sk-sentinel-escaped-4242"
    monkeypatch.setenv("STOKER_TEST_KEY", secret)
    monkeypatch.setenv("FAKE_OPENCODE", "leak-escaped")
    cfg = paths.config_dir() / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text('[provider]\nbase_url = "https://gateway.example.test"\nkey_env = "STOKER_TEST_KEY"\n')
    run_dir = runner.new_run_dir("t")
    runner.run(request(tmp_path, config=load_config(None)), run_dir)
    for path in run_dir.iterdir():
        assert secret not in path.read_text(), path.name
    assert secret not in capsys.readouterr().out
    for line in (run_dir / "events.jsonl").read_text().splitlines():
        assert secret not in json.dumps(json.loads(line), ensure_ascii=False), "a decoded event holds the key"


def test_review_runs_with_read_only_git_env(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "ok")
    seen = {}
    real = runner.subprocess.Popen

    def spy(cmd, **kw):
        seen.update(kw.get("env") or {})  # git calls made while building the config carry no env
        return real(cmd, **kw)

    monkeypatch.setattr(runner.subprocess, "Popen", spy)
    runner.run(request(tmp_path), runner.new_run_dir("t"))
    assert seen["GIT_OPTIONAL_LOCKS"] == "0" and seen["GIT_CONFIG_VALUE_0"] == "false"


def test_codex_on_subscription_never_gets_the_api_key(tmp_path, monkeypatch):
    import dataclasses
    from stoker import config as cfg_mod
    cfg = load_config(None)
    cfg = dataclasses.replace(cfg, provider=dataclasses.replace(cfg.provider, key_env="STOKER_T_API"),
                              codex=dataclasses.replace(cfg.codex, auth="chatgpt"))
    monkeypatch.setenv("STOKER_T_API", "k")
    monkeypatch.setattr(cfg_mod, "ENV_FILE_NAMES", {"STOKER_T_API"})
    assert "STOKER_T_API" not in runner.runner_env(request(tmp_path, config=cfg, runner="codex"))
    assert "STOKER_T_API" in runner.runner_env(request(tmp_path, config=cfg, runner="opencode"))


def test_codex_on_subscription_never_gets_a_key_exported_by_the_shell(tmp_path, monkeypatch):
    import dataclasses
    from stoker import config as cfg_mod
    cfg = load_config(None)
    cfg = dataclasses.replace(cfg, provider=dataclasses.replace(cfg.provider, key_env="STOKER_T_API"),
                              codex=dataclasses.replace(cfg.codex, auth="chatgpt"))
    monkeypatch.setenv("STOKER_T_API", "k")
    monkeypatch.setattr(cfg_mod, "ENV_FILE_NAMES", set())
    assert "STOKER_T_API" not in runner.runner_env(request(tmp_path, config=cfg, runner="codex"))


def test_invalid_utf8_on_stderr_never_stops_the_drain(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "bad-stderr")
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path, timeout=10), run_dir)
    assert result.status == "ok"
    assert "broken" in (run_dir / "stderr.log").read_text()


def test_a_line_that_is_not_json_is_never_written_raw(fake, tmp_path, monkeypatch):
    """A truncated line may hold an escaped key that no filter recognises: only a fixed marker is kept."""
    secret = "sk-test-sentinel-trunc-0123456789"
    monkeypatch.setenv("FAKE_OPENCODE", "leak-truncated")
    monkeypatch.setenv("STOKER_TEST_KEY", secret)
    from stoker import paths
    cfg = paths.config_dir() / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text('[provider]\nbase_url = "https://gateway.example.test"\nkey_env = "STOKER_TEST_KEY"\n')
    run_dir = runner.new_run_dir("t")
    runner.run(request(tmp_path, config=load_config(None)), run_dir)
    events = (run_dir / "events.jsonl").read_text()
    assert "\\u" not in events and secret not in events
    assert "not JSON" in events


def test_oversized_runner_output_stays_bounded(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "huge-line")
    monkeypatch.setattr(runner, "MAX_LINE", 40_000)
    monkeypatch.setattr(runner, "MAX_ANSWER", 20_000)
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path), run_dir)
    assert result.status == "ok"
    events = (run_dir / "events.jsonl").read_text()
    assert "z" * 40_001 not in events and "longer than" in events
    answer = (run_dir / "result.md").read_text()
    assert len(answer) < 25_000 and "cut" in answer
    assert "All good." in answer
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta.get("unmetered") is True  # a skipped line may have carried usage: the worst case is counted


def test_stderr_log_stays_bounded(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "bad-stderr")
    monkeypatch.setattr(runner, "MAX_STDERR", 5_000)
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path), run_dir)
    assert result.status == "ok"
    assert (run_dir / "stderr.log").stat().st_size < 7_000


@pytest.mark.parametrize("wait", [False, True])
@pytest.mark.parametrize("measured_first", [False, True])
def test_open_step_counts_worst_case(fake, tmp_path, monkeypatch, wait, measured_first):
    events = []
    if measured_first:
        events += [{"type": "step_start"}, {"type": "step_finish", "part": {"tokens": {"input": 10, "output": 0}}}]
    events += [{"type": "step_start"}, {"type": "text", "part": {"text": "partial"}}]
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps(events))
    if wait:
        monkeypatch.setenv("FAKE_OPENCODE_WAIT", "1")
    run_dir = runner.new_run_dir()
    result = runner.run(request(tmp_path, timeout=1 if wait else 10, max_tokens=1000), run_dir)
    meta = json.loads((run_dir / "meta.json").read_text())
    assert result.status == ("timeout" if wait else "ok")
    assert ("may be incomplete" in (run_dir / "result.md").read_text()) is not wait  # a timeout already says so
    assert meta["unmetered"] is True and meta["assumed_tokens"] == 1000
    assert meta["assumed_cost"] == pytest.approx(0.01)
    assert meta["tokens"]["input"] == (10 if measured_first else 0)


@pytest.mark.parametrize("payload", [None, {}, {"input": None}, {"input": -1}, {"output": 1.5},
                                    {"input": "12"}, {"input": True}, {"cache": {"read": -1}},
                                    {"input": 10, "output": -1}])
def test_invalid_opencode_usage_counts_worst_case(fake, tmp_path, monkeypatch, payload):
    events = [{"type": "step_start"}, {"type": "step_finish", "part": {"tokens": payload}},
              {"type": "text", "part": {"text": "answer"}}]
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps(events))
    run_dir = runner.new_run_dir()
    runner.run(request(tmp_path, max_tokens=1000), run_dir)
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta["unmetered"] is True and meta["assumed_tokens"] == 1000
    assert sum(meta["tokens"].values()) == 0


def test_completed_zero_usage_is_measured(fake, tmp_path, monkeypatch):
    events = [{"type": "step_start"}, {"type": "step_finish", "part": {"tokens": {"input": 0, "output": 0}}},
              {"type": "text", "part": {"text": "answer"}}]
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps(events))
    run_dir = runner.new_run_dir()
    runner.run(request(tmp_path, max_tokens=1000), run_dir)
    assert not json.loads((run_dir / "meta.json").read_text()).get("unmetered", False)


def test_cache_write_is_counted_in_run_and_budget(fake, tmp_path, monkeypatch):
    from stoker import budget
    events = [{"type": "step_start"}, {"type": "step_finish", "part": {"tokens": {
        "total": 180, "input": 100, "output": 20, "reasoning": 10, "cache": {"read": 20, "write": 30}}}},
        {"type": "text", "part": {"text": "answer"}}]
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps(events))
    run_dir = runner.new_run_dir()
    result = runner.run(request(tmp_path, max_tokens=1000), run_dir)
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta["tokens"]["cache_write"] == 30
    assert budget.total_tokens(meta["tokens"]) == 180
    assert result.cost == pytest.approx((150 * 2 + 30 * 10) / 1_000_000)
    assert budget.spent_today()[0] == 180


def test_cache_writes_trigger_token_cap(fake, tmp_path, monkeypatch):
    events = [{"type": "step_start"}, {"type": "step_finish", "part": {"tokens": {"cache": {"write": 101}}}}]
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps(events))
    assert runner.run(request(tmp_path, max_tokens=100), runner.new_run_dir()).status == "budget"


def test_invalid_step_after_measured_step_counts_both(fake, tmp_path, monkeypatch):
    from stoker import budget
    events = [{"type": "step_start"}, {"type": "step_finish", "part": {"tokens": {"input": 10, "output": 0}}},
              {"type": "step_start"}, {"type": "step_finish", "part": {"tokens": {}}},
              {"type": "text", "part": {"text": "answer"}}]
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps(events))
    run_dir = runner.new_run_dir()
    runner.run(request(tmp_path, max_tokens=1000), run_dir)
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta["unmetered"] and meta["tokens"]["input"] == 10
    assert budget.spent_today() == (1010, pytest.approx(0.01002), False)


@pytest.mark.parametrize("usage", [None, {}, {"input_tokens": 10, "cached_input_tokens": 11}])
def test_invalid_codex_usage_counts_worst_case(fake, tmp_path, monkeypatch, usage):
    events = [{"type": "thread.started", "thread_id": "test"},
              {"type": "item.completed", "item": {"type": "agent_message", "text": "answer"}},
              {"type": "turn.completed", "usage": usage}]
    monkeypatch.setenv("FAKE_CODEX_MODE", "scripted")
    monkeypatch.setenv("FAKE_CODEX_EVENTS", json.dumps(events))
    run_dir = runner.new_run_dir()
    result = runner.run(request(tmp_path, runner="codex", max_tokens=1000), run_dir)
    meta = json.loads((run_dir / "meta.json").read_text())
    assert result.status == "budget" and meta["unmetered"] and meta["assumed_tokens"] == 1000


def test_an_opencode_error_before_any_step_counts_nothing(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "event-error")
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path, max_tokens=2000), run_dir)
    assert result.status == "error"
    assert not json.loads((run_dir / "meta.json").read_text()).get("unmetered")


def test_a_capped_run_stops_at_the_first_unmeasured_step(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "unmeasured-steps")
    run_dir = runner.new_run_dir("t")
    result = runner.run(request(tmp_path, max_tokens=1000), run_dir)
    meta = json.loads((run_dir / "meta.json").read_text())
    assert result.status == "budget" and meta["unmetered"] is True and meta["assumed_tokens"] == 1000


def test_a_key_cut_in_two_by_a_long_line_is_still_masked():
    import io
    secret = "sk-sentinel-0123456789"
    for before in range(65536 - len(secret), 65537):
        target = io.StringIO()
        source = io.StringIO("x" * before + secret + "y" * 70000 + "\nnext " + secret + "\nend")
        runner._copy_redacted(source, target, lambda text: text.replace(secret, "***"), len(secret))
        text = target.getvalue()
        assert secret not in text and text == "x" * before + "***" + "y" * 70000 + "\nnext ***\nend"


@pytest.mark.parametrize("ended", [True, False])
def test_a_codex_answer_without_the_end_of_its_turn_says_so(fake, tmp_path, monkeypatch, ended):
    events = [{"type": "thread.started", "thread_id": "test"},
              {"type": "item.completed", "item": {"type": "agent_message", "text": "answer"}}]
    if ended:
        events.append({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}})
    monkeypatch.setenv("FAKE_CODEX_MODE", "scripted")
    monkeypatch.setenv("FAKE_CODEX_EVENTS", json.dumps(events))
    run_dir = runner.new_run_dir()
    assert runner.run(request(tmp_path, runner="codex"), run_dir).status == "ok"
    assert ("may be incomplete" in (run_dir / "result.md").read_text()) is not ended


LITELLM_SPENT = {"name": "APIError", "data": {"message": "Budget has been exceeded! Current cost: 10.01, Max budget: 10.0",
                                              "statusCode": 422, "isRetryable": False}}
OPENAI_SPENT = {"name": "APIError", "data": {"message": "You exceeded your current quota, please check your plan",
                                             "responseBody": '{"error":{"code":"insufficient_quota"}}'}}
OPENROUTER_SPENT = {"name": "APIError", "data": {"message": "Insufficient credits. Add more to continue", "statusCode": 402}}


@pytest.mark.parametrize("error", [LITELLM_SPENT, OPENAI_SPENT, OPENROUTER_SPENT])
def test_a_provider_out_of_budget_is_told_apart_from_a_failure(fake, tmp_path, monkeypatch, error):
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps([{"type": "error", "sessionID": "ses_f", "error": error}]))
    run_dir = runner.new_run_dir("t")
    assert runner.run(request(tmp_path), run_dir).status == "refused"
    log = (run_dir / "live.log").read_text()
    assert "budget, quota or credits" in log and "do not start another" in log
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta["status"] == "refused" and not meta.get("unmetered")  # nothing ran: nothing counted for today


@pytest.mark.parametrize("message", ["maximum context length exceeded", "Rate limit reached, retry in 2s", "model not found"])
def test_another_provider_error_stays_a_failure(fake, tmp_path, monkeypatch, message):
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    error = {"name": "APIError", "data": {"message": message}}
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps([{"type": "error", "sessionID": "ses_f", "error": error}]))
    assert runner.run(request(tmp_path), runner.new_run_dir("t")).status == "error"


def test_opencode_does_not_add_claudes_global_rules_by_itself(tmp_path):
    """Only `always_attach` decides whether ~/.claude/CLAUDE.md is sent, and it is then sent once."""
    from stoker.opencode_config import run_env
    env = run_env(load_config(None), Choice(PRO.id, "high", "selector", PRO), "review")
    assert env["OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"] == "1"


def test_a_request_echoed_in_an_error_does_not_look_like_a_refusal(fake, tmp_path, monkeypatch):
    """Validation errors can hold the whole request: only the provider's own message, type and code count."""
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    body = json.dumps({"error": {"message": "invalid field", "type": "invalid_request", "input": "handle insufficient_quota"}})
    error = {"name": "APIError", "data": {"message": "Invalid request", "statusCode": 422, "responseBody": body}}
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps([{"type": "error", "sessionID": "ses_f", "error": error}]))
    assert runner.run(request(tmp_path), runner.new_run_dir("t")).status == "error"


def test_a_refusal_is_kept_when_the_runner_hangs_after_it(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_WAIT", "1")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps([{"type": "error", "sessionID": "ses_f", "error": LITELLM_SPENT}]))
    assert runner.run(request(tmp_path, timeout=2), runner.new_run_dir("t")).status == "refused"


@pytest.mark.parametrize("ran", [None, ("item.completed", {"type": "command_execution", "command": "ls", "exit_code": 0}),
                                 ("item.completed", {"type": "reasoning"}), ("item.started", {"type": "command_execution"}),
                                 ("item.updated", {"type": "todo_list"})])
def test_a_codex_refusal_counts_only_when_something_ran(tmp_path, monkeypatch, ran):
    """The events of codex-cli 0.179: a warning item, retries, then the failure."""
    monkeypatch.setenv("PATH", f"{FAKES}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CODEX_MODE", "scripted")
    refused = "unexpected status 422 Unprocessable Entity: Budget has been exceeded! Max budget: 10.0, url: http://x.test/v1/responses"
    monkeypatch.setenv("FAKE_CODEX_EVENTS", json.dumps([
        {"type": "thread.started", "thread_id": "th"},
        {"type": "item.completed", "item": {"id": "i0", "type": "error", "message": "Model metadata not found."}},
        {"type": "turn.started"}, *([{"type": ran[0], "item": {"id": "i1", **ran[1]}}] if ran else []),
        {"type": "error", "message": f"Reconnecting... 1/5 ({refused})"}, {"type": "error", "message": refused},
        {"type": "turn.failed", "error": {"message": refused}}]))
    run_dir = runner.new_run_dir("t")
    assert runner.run(request(tmp_path, runner="codex", max_tokens=1000), run_dir).status == "refused"
    assert json.loads((run_dir / "meta.json").read_text()).get("assumed_tokens") == (1000 if ran else None)
    assert "Responses API" not in (run_dir / "live.log").read_text()


def test_a_refusal_is_kept_when_the_record_cannot_be_written(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPENCODE", "scripted")
    monkeypatch.setenv("FAKE_OPENCODE_EVENTS", json.dumps([{"type": "error", "sessionID": "ses_f", "error": LITELLM_SPENT}]))
    run_dir = runner.new_run_dir("t")
    write = runner.fileio.atomic_write

    def full(path, text, durable=False):
        if '"refused"' in text:
            raise OSError("no space left on device")
        write(path, text, durable)

    monkeypatch.setattr(runner.fileio, "atomic_write", full)
    result = runner.run(request(tmp_path), run_dir)
    assert result.status == "refused" and not result.recorded  # the reservation stays counted


@pytest.mark.parametrize("message", ["You exceeded your current quota. Please retry in 32.5s.",
                                     "Budget exceeded for requests per minute", "Usage limit reached, try again in 20 seconds"])
def test_a_limit_that_passes_by_itself_is_not_a_spent_account(message):
    from stoker.runners.base import account_spent
    assert not account_spent({"message": message}) and not account_spent(message)
    assert account_spent("You've hit your usage limit. Try again in 3 days 2 hours.")
