"""What a runner adapter provides to the common run loop in `stoker.runner`.

An adapter turns a delegation request into a command line, an environment and an optional stdin, and turns each JSON
event of the tool's output into updates the loop understands.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from stoker.config import Config
    from stoker.runner import RunRequest


@dataclass(frozen=True)
class Started:
    session_id: str


@dataclass(frozen=True)
class Action:
    line: str
    work: bool = field(default=True, compare=False)  # False for a notice: nothing ran


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class Tokens:
    input: int
    output: int
    reasoning: int
    cache_read: int
    cache_write: int = 0


@dataclass(frozen=True)
class StepStarted:
    pass


@dataclass(frozen=True)
class StepFinished:
    pass


@dataclass(frozen=True)
class Unmeasured:
    pass


def valid_counts(data: object, keys: tuple[str, ...]) -> bool:
    """Absent fields are allowed; present counts must be non-negative integers."""
    return isinstance(data, dict) and all(type(data[key]) is int and data[key] >= 0 for key in keys if key in data)


@dataclass(frozen=True)
class Failure:
    message: str
    spent: bool = False  # the provider refuses: the account's budget, quota or credits are used up


# LiteLLM (budget_exceeded), OpenAI (insufficient_quota), OpenRouter (credits), Codex on a subscription (usage limit).
_SPENT = re.compile(r"budget(?: has been |[ _])exceeded|exceeded ?budget|exceeded your current quota"
                    r"|insufficient[ _](?:quota|credits|balance)|hit your usage limit|usage[ _]limit[ _]reached", re.IGNORECASE)


# The same words with a short delay are a rate limit, which passes by itself.
_PASSING = re.compile(r"per[ _-]?(?:minute|second)|(?:retry|try again) (?:in|after) [\d.]+ ?m?s", re.IGNORECASE)


def account_spent(error: object) -> bool:
    """Whether a provider's error says that the account cannot pay."""
    words = "\n".join(_provider_words(error))
    return bool(_SPENT.search(words)) and not _PASSING.search(words)


def _provider_words(error: object) -> list[str]:
    """The provider's own message, type and code: the rest of an error can echo the request."""
    if isinstance(error, str):
        try:
            decoded = json.loads(error)
        except ValueError:
            decoded = None
        return _provider_words(decoded) if isinstance(decoded, dict) else [error]
    if not isinstance(error, dict):
        return []
    words = [error[key] for key in ("message", "type", "code") if isinstance(error.get(key), str)]
    for key in ("data", "error", "responseBody"):
        words += _provider_words(error.get(key))
    return words


Update = Started | Action | Text | Tokens | StepStarted | StepFinished | Unmeasured | Failure


class Adapter(Protocol):
    name: str

    def binary(self, config: Config) -> str | None:
        """Resolved path of the tool, or None when it is not installed."""

    def command(self, req: RunRequest, run_dir: Path) -> list[str]: ...

    usage_at_end: bool  # tokens arrive only when the run completes: a run that never reported them is unmetered

    def env(self, req: RunRequest, run_dir: Path) -> dict[str, str]: ...

    def stdin(self, req: RunRequest, run_dir: Path) -> str | None: ...

    def parse(self, event: dict) -> list[Update] | None:
        """Updates of one event; None when the event is not one of the tool's known events."""
