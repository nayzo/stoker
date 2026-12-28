import io
import json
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
