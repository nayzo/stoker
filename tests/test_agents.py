"""Claude's running agents, as the hooks record them for the status line."""
import json
import os
import time

import pytest

from stoker import agents, budget, paths


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))


def event(agent="a1", session="s1", **more):
    return {"agent_id": agent, "session_id": session, "agent_type": "general-purpose", **more}


def task(kind="subagent", status="running"):
    return {"id": "a1", "type": kind, "status": status}


def live():
    return sorted((entry["session"], entry["agent"]) for entry in agents.running())


def test_an_agent_counts_from_its_start_to_its_end():
    assert live() == []
    agents.started(event("a1"))
    agents.started(event("a2"))
    assert live() == [("s1", "a1"), ("s1", "a2")]
    agents.stopped(event("a1"))
    assert live() == [("s1", "a2")]
    agents.stopped(event("a1"))  # said twice, or never seen starting
    assert live() == [("s1", "a2")]


def test_nothing_about_the_task_is_kept():
    agents.started(event("a1", cwd="/private/place", prompt="secret plan", transcript_path="/private/t.jsonl"))
    (file,) = (paths.state_dir() / "agents").iterdir()
    assert file.name == "a1.json" and sorted(json.loads(file.read_text())) == ["claude", "session", "started"]
    assert paths.state_dir().stat().st_mode & 0o077 == 0


@pytest.fixture(params=["windows told apart by process", "by session"])
def two_windows(request, monkeypatch):
    """An agent in each of two windows; the events that follow come from the first one."""
    known = request.param != "by session"  # Claude Code may not give its process number
    for agent, session, pid in (("a2", "s2", 42), ("a1", "s1", 41)):
        as_claude(monkeypatch, pid if known else "")
        agents.started(event(agent, session))


def test_a_session_end_leaves_the_others(two_windows):
    agents.session_ended({"session_id": "s1", "reason": "prompt_input_exit"})
    assert live() == [("s2", "a2")]


def as_claude(monkeypatch, pid):
    monkeypatch.setattr(budget, "_alive", lambda number: True)
    monkeypatch.setenv("CLAUDE_PID", str(pid))


@pytest.mark.parametrize("reason", ["clear", "resume"])
def test_agents_outlive_a_change_of_session(monkeypatch, reason):
    # /clear gives the window a new session id while its background agents go on.
    as_claude(monkeypatch, 41)
    agents.started(event("a1", "s1"))
    agents.session_ended({"session_id": "s1", "reason": reason})
    (entry,) = agents.running()
    assert agents.is_here(entry, "s2")
    agents.turn_ended({"session_id": "s2", "background_tasks": [task()]})
    assert live() == [("s1", "a1")]
    agents.turn_ended({"session_id": "s2", "background_tasks": []})
    assert live() == []


def test_a_session_open_in_two_windows_keeps_their_agents_apart(monkeypatch):
    as_claude(monkeypatch, 41)
    agents.started(event("a1", "s1"))
    as_claude(monkeypatch, 42)
    agents.turn_ended({"session_id": "s1", "background_tasks": []})
    agents.session_ended({"session_id": "s1", "reason": "prompt_input_exit"})
    assert live() == [("s1", "a1")]


def test_what_is_here(monkeypatch):
    as_claude(monkeypatch, 41)
    assert agents.is_here({"claude": 41, "session": "s1"}, "s2") and agents.is_here({"claude": 41}, None)
    assert agents.is_here({"claude": 7, "session": "s1"}, "s1")  # a delegation that outlived a crash, session resumed
    assert not agents.is_here({"claude": 7, "session": "s1"}, "s2") and not agents.is_here({}, None)
    monkeypatch.delenv("CLAUDE_PID")
    assert agents.is_here({"claude": 41, "session": "s1"}, "s1") and not agents.is_here({"claude": None}, None)


def test_an_agent_stopped_by_hand_is_dropped_at_the_end_of_the_response(two_windows):
    # Claude Code sends no SubagentStop for it: its list of background tasks is then the only sign.
    agents.turn_ended({"session_id": "s1", "background_tasks": [task(status="killed"), task("shell"), task("monitor")]})
    assert live() == [("s2", "a2")]


@pytest.mark.parametrize("kind", ["subagent", "workflow", "teammate", "something new"])
def test_a_nested_agent_is_kept_while_the_background_works(kind):
    # Only the outer agent is listed: dropping the unlisted ones would hide a nested agent that runs.
    agents.started(event("outer"))
    agents.started(event("nested"))
    agents.turn_ended({"session_id": "s1", "background_tasks": [task(kind)]})
    assert live() == [("s1", "nested"), ("s1", "outer")]


@pytest.mark.parametrize("tasks", [{}, {"background_tasks": None}, {"background_tasks": "none"}])
def test_without_a_list_of_tasks_nothing_is_dropped(tasks):
    agents.started(event("a1"))
    agents.turn_ended({"session_id": "s1", **tasks})
    assert live() == [("s1", "a1")]


def test_the_agents_of_a_dead_claude_code_are_dropped(monkeypatch):
    agents.started(event("a1"))
    monkeypatch.setattr(budget, "_alive", lambda pid: pid != os.getpid())
    assert live() == [] and not list((paths.state_dir() / "agents").iterdir())


def test_a_start_drops_what_is_dead_even_without_a_status_line(monkeypatch):
    agents.started(event("a1"))
    monkeypatch.setattr(budget, "_alive", lambda pid: False)
    agents.started(event("a2"))
    assert [file.name for file in (paths.state_dir() / "agents").iterdir()] == ["a2.json"]


@pytest.mark.parametrize("pid", ["", "0", "-4", "abc", None])
def test_without_a_process_number_an_agent_still_counts(monkeypatch, pid):
    monkeypatch.delenv("CLAUDE_PID") if pid is None else monkeypatch.setenv("CLAUDE_PID", pid)
    agents.started(event("a1"))
    assert live() == [("s1", "a1")]


def test_a_day_old_agent_no_longer_counts():
    # After a reboot, another program may have the number of the Claude Code that is gone.
    agents.started(event("a1"))
    file = paths.state_dir() / "agents" / "a1.json"
    file.write_text(json.dumps({**json.loads(file.read_text()), "started": time.time() - 24 * 3600 - 1}))
    assert live() == [] and not file.exists()


@pytest.mark.parametrize("text", ["", "{", "[]", "{}", '{"claude": 1e99, "session": "s", "started": 99999999999}', "\udcff",
                                  '{"claude": "x", "session": "s", "started": 99999999999}',
                                  '{"claude": null, "session": 3, "started": 99999999999}'])
def test_a_damaged_file_is_dropped(text):
    agents.started(event("a1"))
    bad = paths.state_dir() / "agents" / "bad.json"
    bad.write_text(text, errors="surrogateescape")
    assert live() == [("s1", "a1")] and not bad.exists()


@pytest.mark.parametrize("bad", ["../x", "", "a/b", "a.b", 7, None, "a" * 200])
def test_an_odd_agent_id_is_ignored(bad):
    agents.started(event(bad))
    agents.stopped(event(bad))
    assert live() == [] and not list(paths.state_dir().parent.rglob("*.json"))


def test_an_event_without_a_session_changes_nothing(monkeypatch):
    monkeypatch.delenv("CLAUDE_PID")
    agents.started({"agent_id": "a1"})
    assert live() == []
    agents.started(event("a1"))
    agents.session_ended({})
    agents.turn_ended({"background_tasks": []})
    assert live() == [("s1", "a1")]
