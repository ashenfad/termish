"""Running a command from an argv, as ``xargs`` and ``find -exec`` do."""

from __future__ import annotations

from typing import NamedTuple

from termish.context import CommandContext, PipeStream
from termish.errors import TerminalError
from termish.fs import FileSystem


class Dispatched(NamedTuple):
    """What a command produced."""

    #: Its stdout, byte for byte, whether or not it succeeded.
    output: bytes
    #: What it said on stderr while succeeding (a warning), or "".
    stderr: str
    #: How it failed: missing (127), exited nonzero, or raised. None when
    #: it succeeded.
    failure: TerminalError | None


def dispatch_argv(argv: list[str], fs: FileSystem, env: dict[str, str]) -> Dispatched:
    """Run ``argv`` (``[name, *args]``) with empty stdin.

    The argv is dispatched as it is, never re-parsed by the shell, through
    the same table the interpreter uses, injected commands included.
    A failure is returned, not raised, so the caller can pass on what the
    command wrote before it: ``diff`` exits 1 having printed a difference.
    """
    # Deferred: core imports the command modules that import this one.
    from termish.interpreter.core import _resolve_command, command_failure

    name, *args = argv
    func = _resolve_command(name)
    if func is None:
        missing = TerminalError(f"{name}: command not found", exit_code=127)
        return Dispatched(b"", "", missing)

    stdout = PipeStream()
    failure: TerminalError | None = None
    warning = ""
    try:
        result = func(
            CommandContext(args=args, stdin=PipeStream(), stdout=stdout, fs=fs, env=env)
        )
        if result is not None and result.exit_code != 0:
            failure = command_failure(name, result)
        elif result is not None:
            warning = result.stderr
    except TerminalError as e:
        failure = e
    except Exception as e:
        failure = TerminalError(f"{name}: execution error: {e}")
    return Dispatched(stdout.getvalue(), warning, failure)


def stderr_of(e: TerminalError) -> str:
    """What a failure shows on stderr ("" if it failed silently)."""
    return e.message if e.stderr is None else e.stderr


def join_stderr(parts: list[str]) -> str:
    """Several commands' stderr as one, each as written: a newline is
    added only where one is missing, so blank lines survive."""
    return "".join(p if p.endswith("\n") else p + "\n" for p in parts if p)
