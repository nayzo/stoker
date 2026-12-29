import os

from stoker import __version__, cli


def test_version_flag_prints_version(capsys):
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"stoker {__version__}"


def test_no_command_prints_help_and_returns_2(capsys):
    assert cli.main([]) == 2
    assert "usage: stoker" in capsys.readouterr().out


def test_unexpected_error_is_one_clean_line(monkeypatch, capsys):
    from stoker import cli
    import argparse

    def boom(args):
        raise RuntimeError("boom sk-hidden-0000")

    real = cli.build_parser

    def parser():
        p = real()
        sub = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
        sub.add_parser("boom").set_defaults(handler=boom)
        return p

    monkeypatch.setattr(cli, "build_parser", parser)
    monkeypatch.delenv("STOKER_DEBUG", raising=False)
    assert cli.main(["boom"]) == 1
    err = capsys.readouterr().err
    assert "internal error" in err and "RuntimeError" in err and "sk-hidden" not in err and "Traceback" not in err


def test_state_folder_is_made_private(capsys):
    from stoker import paths
    state = paths.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    state.chmod(0o755)
    old = os.umask(0o022)
    try:
        cli.main(["runs"])
    finally:
        os.umask(old)
    assert state.stat().st_mode & 0o777 == 0o700


def test_making_the_state_private_never_creates_it():
    from stoker import paths
    assert not paths.state_dir().exists()
    paths.secure_state_dir()
    assert not paths.state_dir().exists()


def test_a_question_without_a_terminal_says_what_to_run(monkeypatch, capsys):
    """`! stoker configure` in Claude Code has no terminal to answer from."""
    from stoker import cli

    def no_terminal(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", no_terminal)
    assert cli.main(["init"]) == 2
    err = capsys.readouterr().err
    assert "internal error" not in err and "terminal" in err and "stoker config set" in err and "--yes" in err
