"""Claude Code hooks, run as `<python> -m stoker hook <name>`. A hook must never break Claude Code: every failure
is swallowed and prints at most one short line.

- statusline: prints the user's own status line (`--wrap "<command>"`) then one stoker line, and records Claude's
  rate limits for the economy mode. Costs no token: only the user sees it.
- session-start: one systemMessage for the user about the delegation and economy modes; in proactive mode, a standing
  instruction added to Claude's context.
- prompt-submit: one line for Claude, only while the economy mode is active and delegation is not off.
- agent-start, agent-stop, turn-end, session-end: keep the list of Claude's running agents, for the status line.

session-start and prompt-submit read the hook's JSON for its `cwd`, so a project overlay that lowers the delegation mode
applies.
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from stoker import agents, budget, eco, paths
from stoker.config import Config, load_config, user_config_file

GREEN, YELLOW, RED, DIM, RESET = "\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[0m"
REACH_CACHE_S = 60


def _pct(value: float, warn: float, alert: float) -> str:
    color = RED if value >= alert else YELLOW if value >= warn else GREEN
    return f"{color}{value:.0f}%{RESET}"


def _runs_today() -> int:
    runs = paths.runs_dir()
    prefix = datetime.now().strftime("%Y%m%d-")
    return sum(1 for run in runs.glob(prefix + "*") if run.is_dir()) if runs.is_dir() else 0


def provider_reachable(base_url: str) -> bool | None:
    """TCP connect to the provider host, cached: the status line runs often."""
    if not base_url:
        return None
    cache = paths.state_dir() / "reach-cache.json"
    try:
        cached = json.loads(cache.read_text())
        if cached.get("url") == base_url and time.time() - cached["at"] < REACH_CACHE_S:
            return cached["ok"]
    except (OSError, ValueError, KeyError):
        pass
    url = urllib.parse.urlparse(base_url)
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        with socket.create_connection((url.hostname or "", port), timeout=1):
            ok = True
    except OSError:
        ok = False
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"url": base_url, "at": time.time(), "ok": ok}))
    except OSError:
        pass
    return ok


SLOW_EFFORTS = ("xhigh", "max")  # efforts shown in yellow: slow and expensive


def _short_model(entry: dict) -> str:
    """The model name without its provider prefix (openrouter/openai/gpt-5 -> gpt-5); the runner when unknown.

    Not shortened further: the last word of `gpt-4o` or `claude-sonnet-4-5` would say nothing.
    """
    model = str(entry.get("model") or "").strip()
    if not model or model == "?":
        return str(entry.get("runner") or "run")
    return model.rsplit("/", 1)[-1] or model


def _here(entries: list[dict], session: str | None) -> list[dict]:
    return [entry for entry in entries if agents.is_here(entry, session)]


def _count(entries: list[dict], session: str | None) -> str | None:
    """`1 here, 3 total`, or None when there is nothing to tell apart: all in this window, or not known for each of them
    (a delegation started in a terminal, an old Claude Code)."""
    here = len(_here(entries, session))
    known = (session or agents.claude_pid()) and all(entry.get("session") or entry.get("claude") for entry in entries)
    return f"{here} here, {len(entries)} total" if known and here != len(entries) else None


def agents_text(entries: list[dict], session: str | None) -> str | None:
    """Claude's running agents, None without any: `✳ 2 agents`, or `✳ 1 here, 3 total` when other sessions have some."""
    if not entries:
        return None
    count = _count(entries, session) or f"{len(entries)} agent{'s' if len(entries) > 1 else ''}"
    return f"✳ {GREEN}{count}{RESET}"


def running_text(entries: list[dict], session: str | None = None) -> str:
    """`idle`, or the longest-running delegation (of this session first) as model·effort, then how many run: (N), or
    (N here, N total) when other sessions have some."""
    if not entries:
        return "idle"
    first = min(_here(entries, session) or entries, key=lambda e: float(e.get("started") or 0))
    text = _short_model(first)
    effort = first.get("effort")
    if effort:
        text += f"·{effort}"
    text = f"{YELLOW if effort in SLOW_EFFORTS else GREEN}{text}{RESET}"
    return f"{text} ({_count(entries, session) or len(entries)})"


BUDGET_WARN = 0.8  # share of a daily budget from which the status line turns yellow


def _short_count(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if value >= 1000:
        return f"{value / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    return str(int(value))


def _against(value: float, limit: float | None, text: str) -> str:
    if limit is None:
        return text
    share = value / limit if limit else 1.0
    color = RED if share >= 1 else YELLOW if share >= BUDGET_WARN else GREEN
    return f"{color}{text}{RESET}"


def spend_text(config) -> str | None:
    """Today's estimated spend, against the daily budgets when set: '$0.42/5.00 today, 1.2M/2M tok'."""
    tokens, cost, _ = budget.spent_today()
    parts = []
    if cost > 0 or config.daily_budget is not None:
        money = _against(cost, config.daily_budget, f"${cost:.2f}")
        parts.append(money + (f"/{config.daily_budget:.2f}" if config.daily_budget is not None else "") + " today")
    if config.daily_token_budget is not None:
        parts.append(_against(tokens, config.daily_token_budget, _short_count(tokens))
                     + f"/{_short_count(config.daily_token_budget)} tok")
    return ", ".join(parts) or None


def statusline_text(data: dict) -> str:
    config = load_config(None)
    rate = data.get("rate_limits") or {}
    eco.record_rate(rate)
    parts = []
    five, week = rate.get("five_hour") or {}, rate.get("seven_day") or {}
    if five.get("used_percentage") is not None:
        text = f"5h {_pct(float(five['used_percentage']), 60, config.eco.five_hour)}"
        if five.get("resets_at"):
            text += f" (reset {eco.when(five['resets_at'])})"
        parts.append(text)
    if week.get("used_percentage") is not None:
        parts.append(f"7d {_pct(float(week['used_percentage']), 70, config.eco.weekly)}")
    state = eco.state(config.eco)
    if state.active:
        parts.append(f"{YELLOW}eco on ({state.source}) until {eco.when(state.until)}{RESET}")
    elif state.source == "suspended":
        parts.append(f"{DIM}eco off until {eco.when(state.until)}{RESET}")
    else:
        parts.append(f"{DIM}eco auto{RESET}")
    session = data.get("session_id") if isinstance(data.get("session_id"), str) else None
    claude = agents_text(agents.running(), session)
    if claude:
        parts.append(claude)
    delegations = f"⇄ {running_text(budget.running(), session)}"  # the whole line is stoker's: the arrow marks delegations
    delegations += f", {_runs_today()} today"
    spend = spend_text(config)
    if spend:
        delegations += f", {spend}"
    reachable = provider_reachable(config.provider.base_url)
    if reachable is False:
        delegations += f" {RED}provider unreachable{RESET}"
    if any(paths.state_dir().glob("refused-*.json")):
        from stoker.runner import account_identity
        times = filter(None, (budget.refused_at(account_identity(config, subscription)) for subscription in (False, True)))
        latest = max(times, default=None)
        if latest is not None:
            delegations += f" {RED}provider budget spent ({eco.when(latest)}){RESET}"
    parts.append(delegations)
    return " | ".join(parts)


def statusline(argv: list[str]) -> int:
    raw = sys.stdin.read()
    if len(argv) >= 2 and argv[0] == "--wrap" and argv[1]:
        try:
            own = subprocess.run(argv[1], shell=True, input=raw, capture_output=True, text=True, timeout=5).stdout
            if own.strip():
                print(own.rstrip("\n"))
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        data = json.loads(raw) if raw.strip() else {}
        print(statusline_text(data))
    except Exception as exc:  # noqa: BLE001
        print(f"stoker: status line error ({type(exc).__name__})")
    return 0


PROACTIVE_CONTEXT = """\
stoker is installed with proactive delegation. Use the stoker skill on your own initiative for a substantial, checkable
task with a clear gain: exploring unfamiliar code, logs or long documents, comparing options, a second opinion, or
mechanical code (tests, repetitive refactors) in a worktree. Before opening or updating a pull request, cross-review
the change once (/stoker:review). On important topics (architecture, security, a hard bug), cross-review: independent
analyses, then your own verdict. Never delegate decisions, tasks of two or three reads, production, secrets or personal
data, or the final wording of a commit. Announce each delegation. An explicit request from the user always wins: "with
stoker" delegates, "without stoker" stops delegation for that request, economy mode included."""

MODE_MESSAGES = {
    "proactive": "stoker: proactive delegation (change: stoker config set delegation.mode on-demand).",
    "on-demand": "stoker: delegation on-demand, only when asked or in economy mode.",
    "off": "stoker: delegation off (stoker config set delegation.mode proactive to turn it on).",
}


def _hook_config() -> Config | None:
    """The config as it applies to the session's project: the hook's JSON carries its cwd. None when the project's
    config cannot be loaded: then the hooks say nothing, rather than fall back to a mode the project may have lowered."""
    try:
        cwd = json.loads(sys.stdin.read() or "{}").get("cwd")
    except (ValueError, AttributeError):
        cwd = None
    if isinstance(cwd, str) and cwd and Path(cwd).is_dir():
        try:
            return load_config(Path(cwd))
        except Exception:  # noqa: BLE001
            return None
    return load_config(None)


def session_start() -> int:
    try:
        config = _hook_config()
        if config is None:
            return 0
        from stoker import install
        install.harden_commands()
        root = install.plugin_root()
        if root is not None:
            install.refresh_statusline(root)
        if not user_config_file().is_file():
            setup = "/stoker:setup" if root is not None else "`stoker init`"
            print(json.dumps({"systemMessage": f"stoker is installed but not set up yet: run {setup}.",
                              "suppressOutput": True}))
            return 0
        mode = config.delegation_mode
        state = eco.state(config.eco)
        if mode == "off":
            message = ""
        elif state.active:
            message = f"stoker: economy mode on ({state.why}) until {eco.when(state.until)}: Claude delegates as much as it can."
            if state.source == "forced":
                message += " Forced by hand: `! stoker eco auto` once the quota is reset."
        elif state.source == "suspended":
            message = "stoker: economy mode off by hand (`! stoker eco auto` to go back to automatic)."
        else:
            message = "stoker: economy mode automatic (it turns on when Claude's quota runs high). Force it: `! stoker eco on`"
        output: dict = {"systemMessage": " ".join(filter(None, (MODE_MESSAGES[mode], message))), "suppressOutput": True}
        if mode == "proactive":
            # The slash commands come with the plugin only.
            context = PROACTIVE_CONTEXT if root is not None else PROACTIVE_CONTEXT.replace(" (/stoker:review)", "")
            output["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": context}
        print(json.dumps(output))
    except Exception:  # noqa: BLE001
        pass
    return 0


def prompt_submit() -> int:
    try:
        config = _hook_config()
        if config is None:
            return 0
        state = eco.state(config.eco)
        if state.active and config.delegation_mode != "off" and user_config_file().is_file():
            print(f"[stoker] ECONOMY MODE ON ({state.why}) until {eco.when(state.until)}: delegate with stoker everything "
                  "that can be delegated, medium reads included; verify only the findings that change a decision; "
                  "keep answers short. Decisions and verdicts stay with Claude.")
    except Exception:  # noqa: BLE001
        pass
    return 0


def _agent_event(record: Callable[[dict], None]) -> int:
    """Silent whatever happens: Claude Code may show what a hook prints, or give it to Claude."""
    try:
        data = json.loads(sys.stdin.read())
        if isinstance(data, dict):
            record(data)
    except Exception:  # noqa: BLE001
        pass
    return 0


HOOKS = {"statusline": statusline, "session-start": lambda argv: session_start(),
         "prompt-submit": lambda argv: prompt_submit(),
         "agent-start": lambda argv: _agent_event(agents.started),
         "agent-stop": lambda argv: _agent_event(agents.stopped),
         "turn-end": lambda argv: _agent_event(agents.turn_ended),
         "session-end": lambda argv: _agent_event(agents.session_ended)}
