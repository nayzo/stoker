"""Claude's running agents, for the status line: one small file per agent in the state folder, written and removed by the
hooks. It is named after the agent and holds its session, Claude Code's process number and a start time: nothing about
what the agent does.

Claude Code sends no event for an agent stopped by hand, nor when it is killed itself: see `turn_ended` and `running`.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from pathlib import Path

from stoker import budget, fileio, paths

MAX_AGE_S = 24 * 3600  # after a reboot, another program may have the number of a Claude Code that is gone
AGENT_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
NOT_AGENTS = ("shell", "monitor")  # background tasks that say nothing about agents


def _folder() -> Path:
    return paths.state_dir() / "agents"


def _file(agent: object) -> Path | None:
    return _folder() / f"{agent}.json" if isinstance(agent, str) and AGENT_ID.fullmatch(agent) else None


def _remove(file: Path) -> None:
    with contextlib.suppress(OSError):
        file.unlink(missing_ok=True)


def claude_pid() -> int | None:
    """Claude Code's process number: one per window, the same in its hooks, status line and commands. Unlike the session
    id, it does not change on /clear. None when Claude Code does not give it."""
    try:
        pid = int(os.environ.get("CLAUDE_PID", ""))
    except ValueError:
        return None
    return pid if pid > 0 else None


def is_here(entry: dict, session: str | None) -> bool:
    """An agent or a delegation of this window, or of its session (resumed in another process)."""
    claude = claude_pid()
    return bool(claude and entry.get("claude") == claude) or bool(session and entry.get("session") == session)


def running() -> list[dict]:
    """The running agents of every session. Removes the files of a Claude Code that is gone, old or damaged ones."""
    entries = []
    for file in _folder().glob("*.json"):
        try:
            entry = json.loads(file.read_text())
            claude, session, started_at = entry["claude"], entry["session"], float(entry["started"])
            live = (isinstance(session, str) and time.time() - started_at < MAX_AGE_S
                    and (claude is None or budget._alive(int(claude))))
        except (KeyError, TypeError, ValueError, OverflowError):
            live = False
        except OSError:
            continue  # it has just ended
        if live:
            entries.append({"agent": file.stem, "session": session, "claude": claude, "started": started_at})
        else:
            _remove(file)
    return entries


def started(data: dict) -> None:
    """SubagentStart."""
    file, session = _file(data.get("agent_id")), data.get("session_id")
    if file is None or not isinstance(session, str):
        return
    running()  # without a status line, nothing else removes what is dead
    paths.state_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    paths.secure_state_dir()
    fileio.atomic_write(file, json.dumps({"session": session, "claude": claude_pid(), "started": time.time()}))


def stopped(data: dict) -> None:
    """SubagentStop."""
    file = _file(data.get("agent_id"))
    if file is not None:
        _remove(file)


def _drop_all(session: object) -> None:
    """Every agent of this process, or of the session when a process number is missing."""
    claude = claude_pid()
    for entry in running():
        known = claude and entry["claude"]
        if entry["claude"] == claude if known else entry["session"] == session:
            _remove(_folder() / f"{entry['agent']}.json")


def session_ended(data: dict) -> None:
    """SessionEnd. After /clear or /resume, Claude Code goes on and so do its background agents."""
    if data.get("reason") not in ("clear", "resume"):
        _drop_all(data.get("session_id"))


def turn_ended(data: dict) -> None:
    """Stop, the end of a response: with no agent left in the background, the window has none at all. While one runs
    nothing is dropped, since an agent nested in it is not listed. Claude Code versions without the list change nothing."""
    tasks = data.get("background_tasks")
    if not isinstance(tasks, list):
        return
    if not any(isinstance(task, dict) and task.get("status") == "running" and task.get("type") not in NOT_AGENTS
               for task in tasks):
        _drop_all(data.get("session_id"))
