import io
import json
import re
import subprocess

import pytest

from stoker import config, eco, hooks


@pytest.fixture
def set_mode():
    def write(mode: str) -> None:
        path = config.user_config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'[delegation]\nmode = "{mode}"\n')
    return write


def run_start(monkeypatch, capsys, payload="{}"):
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    assert hooks.session_start() == 0
    return json.loads(capsys.readouterr().out.strip())


def run_prompt(monkeypatch, capsys, payload="{}"):
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    assert hooks.prompt_submit() == 0
    return capsys.readouterr().out


def test_nothing_is_delegated_before_the_setup(monkeypatch, capsys, tmp_path):
    # Just installed: telling Claude to delegate would only make every delegation fail.
    monkeypatch.setattr(eco, "state", lambda settings: eco.EcoState(True, "test", None, "forced"))
    out = run_start(monkeypatch, capsys)
    assert "hookSpecificOutput" not in out and "`stoker init`" in out["systemMessage"]
    assert run_prompt(monkeypatch, capsys) == ""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/stoker").write_text("")
    monkeypatch.setenv("STOKER_PLUGIN_ROOT", str(tmp_path))
    assert "/stoker:setup" in run_start(monkeypatch, capsys)["systemMessage"]


def test_the_package_is_not_told_about_the_plugins_commands(set_mode, monkeypatch, capsys, tmp_path):
    set_mode("proactive")
    assert "/stoker:" not in run_start(monkeypatch, capsys)["hookSpecificOutput"]["additionalContext"]
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/stoker").write_text("")
    monkeypatch.setenv("STOKER_PLUGIN_ROOT", str(tmp_path))
    assert "/stoker:review" in run_start(monkeypatch, capsys)["hookSpecificOutput"]["additionalContext"]


def test_proactive_injects_context(set_mode, monkeypatch, capsys):
    set_mode("proactive")
    out = run_start(monkeypatch, capsys)
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert out["hookSpecificOutput"]["additionalContext"].startswith("stoker is installed with proactive delegation.")
    assert "proactive delegation" in out["systemMessage"]
    assert out["suppressOutput"] is True


def test_on_demand_injects_nothing(set_mode, monkeypatch, capsys):
    set_mode("on-demand")
    out = run_start(monkeypatch, capsys)
    assert "hookSpecificOutput" not in out and "on-demand" in out["systemMessage"]


def test_off_says_so_and_silences_economy(set_mode, monkeypatch, capsys):
    set_mode("off")
    eco.force(1)
    out = run_start(monkeypatch, capsys)
    assert "hookSpecificOutput" not in out and "delegation off" in out["systemMessage"]
    assert run_prompt(monkeypatch, capsys) == ""


def test_economy_line_still_printed_on_demand(set_mode, monkeypatch, capsys):
    set_mode("on-demand")
    eco.force(1)
    assert "ECONOMY MODE ON" in run_prompt(monkeypatch, capsys)


def test_project_overlay_off_applies_from_hook_cwd(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "shop"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    overlay = config.config_dir_projects() / "shop.toml"
    overlay.parent.mkdir(parents=True, exist_ok=True)
    overlay.write_text('[delegation]\nmode = "off"\n')
    eco.force(1)
    payload = json.dumps({"cwd": str(repo)})
    assert "hookSpecificOutput" not in run_start(monkeypatch, capsys, payload)
    assert run_prompt(monkeypatch, capsys, payload) == ""


def test_bad_payload_falls_back_to_user_config(set_mode, monkeypatch, capsys):
    set_mode("proactive")
    assert "hookSpecificOutput" in run_start(monkeypatch, capsys, "not json")


def test_proactive_context_names_the_limits():
    text = hooks.PROACTIVE_CONTEXT
    for word in ("decisions", "production", "secrets", "without stoker", "cross-review", "explicit"):
        assert word in text
    assert len(text.splitlines()) <= 10


def test_broken_project_config_injects_nothing(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "shop"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    overlay = config.config_dir_projects() / "shop.toml"
    overlay.parent.mkdir(parents=True, exist_ok=True)
    overlay.write_text('[delegation]\nmode = "off"\n[models]\nefforts = []\n')
    eco.force(1)
    payload = json.dumps({"cwd": str(repo)})
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    hooks.session_start()
    assert "hookSpecificOutput" not in capsys.readouterr().out
    assert run_prompt(monkeypatch, capsys, payload) == ""


# --- running agents and delegations ---------------------------------------------------------------------------------

def _plain(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def _run(session=None, model="gpt-5.2", started=100):
    return {"model": model, "effort": "high", "started": started, **({"session": session} if session else {})}


def _agents(*sessions):
    return [{"agent": f"a{i}", "session": session, "started": i} for i, session in enumerate(sessions)]


def test_agents_of_this_session_alone_need_no_split():
    assert hooks.agents_text([], "s1") is None
    assert _plain(hooks.agents_text(_agents("s1"), "s1")) == "✳ 1 agent"
    assert _plain(hooks.agents_text(_agents("s1", "s1"), "s1")) == "✳ 2 agents"


def test_agents_of_other_sessions_are_told_apart():
    assert _plain(hooks.agents_text(_agents("s1", "s2", "s3"), "s1")) == "✳ 1 here, 3 total"
    assert _plain(hooks.agents_text(_agents("s2"), "s1")) == "✳ 0 here, 1 total"


def test_an_unknown_session_shows_the_total_only():
    assert _plain(hooks.agents_text(_agents("s2", "s3"), None)) == "✳ 2 agents"
    assert _plain(hooks.running_text([_run("s2")], None)) == "gpt-5.2·high (1)"


def test_delegations_of_other_sessions_are_told_apart():
    here, older = _run("s1", "gpt-5.2-pro", 200), _run("s2", started=50)
    assert _plain(hooks.running_text([here], "s1")) == "gpt-5.2-pro·high (1)"
    assert _plain(hooks.running_text([older, here], "s1")) == "gpt-5.2-pro·high (1 here, 2 total)"  # this session's first
    assert _plain(hooks.running_text([older, _run("s3", "glm-5", 10)], "s1")) == "glm-5·high (0 here, 2 total)"


def test_without_knowing_who_started_it_only_the_total_is_shown():
    # Started in a terminal, or by a Claude Code too old to say: it may well be from this window.
    unknown = {**_run(started=10), "session": None, "claude": None}
    assert _plain(hooks.running_text([unknown], "s1")) == "gpt-5.2·high (1)"
    assert _plain(hooks.running_text([_run("s1"), _run(started=10)], "s1")) == "gpt-5.2·high (2)"


def test_a_window_keeps_its_own_after_clear(monkeypatch):
    monkeypatch.setenv("CLAUDE_PID", "41")
    mine, other = {"session": "old", "claude": 41, "started": 1}, {"session": "s2", "claude": 42, "started": 2}
    assert _plain(hooks.agents_text([mine], "new")) == "✳ 1 agent"
    assert _plain(hooks.agents_text([mine, other], "new")) == "✳ 1 here, 2 total"
    assert _plain(hooks.running_text([{**other, "model": "glm-5"}, {**mine, "model": "gpt-5.2"}], "new")) == "gpt-5.2 (1 here, 2 total)"


@pytest.mark.parametrize("session, expected", [("s1", "✳ 1 here, 2 total | ⇄ idle"), (None, "✳ 2 agents | ⇄ idle"),
                                               ("", "✳ 2 agents | ⇄ idle"), (4, "✳ 2 agents | ⇄ idle")])
def test_the_line_shows_the_agents_before_the_delegations(monkeypatch, session, expected):
    monkeypatch.setattr(hooks, "provider_reachable", lambda url: None)
    assert "✳" not in hooks.statusline_text({"session_id": "s1"})
    for name, owner in (("a1", "s1"), ("a2", "s2")):
        feed(monkeypatch, "agent-start", {"agent_id": name, "session_id": owner})
    assert expected in _plain(hooks.statusline_text({} if session is None else {"session_id": session}))


def feed(monkeypatch, name, payload):
    monkeypatch.setattr("sys.stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload)))
    return hooks.HOOKS[name]([])


AGENT_HOOKS = ("agent-start", "agent-stop", "turn-end", "session-end")


def test_each_agent_hook_does_its_part(monkeypatch, capsys):
    from stoker import agents
    agent = {"agent_id": "a1", "session_id": "s1"}
    for ending in ({"name": "agent-stop", **agent}, {"name": "turn-end", "session_id": "s1", "background_tasks": []},
                   {"name": "session-end", "session_id": "s1"}):
        feed(monkeypatch, "agent-start", agent)
        assert len(agents.running()) == 1
        feed(monkeypatch, ending.pop("name"), ending)
        assert agents.running() == []
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("name", AGENT_HOOKS)
@pytest.mark.parametrize("payload", ["", "not json", "[]", "null", '{"agent_id": 3}'])
def test_agent_hooks_are_silent_on_any_input(monkeypatch, capsys, name, payload):
    assert feed(monkeypatch, name, payload) == 0
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("name", AGENT_HOOKS)
def test_agent_hooks_survive_a_state_folder_that_cannot_be_written(monkeypatch, capsys, name, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "file"))
    assert feed(monkeypatch, name, {"agent_id": "a1", "session_id": "s1", "background_tasks": []}) == 0
    assert capsys.readouterr() == ("", "")
