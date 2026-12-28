"""Runner adapters: the tools a delegation can run through."""

from __future__ import annotations

from stoker.runners.base import Adapter


def get(runner: str) -> Adapter:
    if runner == "opencode":
        from stoker.runners.opencode import ADAPTER
    elif runner == "codex":
        from stoker.runners.codex import ADAPTER
    else:
        raise ValueError(f"unknown runner {runner!r}")
    return ADAPTER
