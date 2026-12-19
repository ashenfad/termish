import pytest

from termish import (
    ArgvResult,
    CommandResult,
    MemoryFS,
    TerminalError,
    execute,
    run_argv,
)


def test_builtin_binary_and_literal_argv():
    fs = MemoryFS()
    assert run_argv(["cat"], fs, stdin=b"\xff\x00").stdout == b"\xff\x00"
    assert run_argv(["echo", "$HOME", "*", ";", "x y"], fs).stdout == b"$HOME * ; x y\n"
    assert run_argv(["false"], fs) == ArgvResult(1, b"", b"")
    with pytest.raises(FileNotFoundError):
        run_argv(["lost"], fs)


def test_partial_output_and_separate_stderr():
    def probe(ctx):
        ctx.stdout.write(ctx.env.pop("key"))
        if ctx.args:
            raise TerminalError("broken", exit_code=9)
        return CommandResult(stderr="warning")

    fs = MemoryFS()
    env = {"key": "partial"}

    def call(*args):
        return run_argv(["echo", *args], fs, commands={"echo": probe}, env=env)

    assert call() == ArgvResult(0, b"partial", b"warning\n")
    assert call("fail") == ArgvResult(9, b"partial", b"broken\n")
    assert env == {"key": "partial"}


def test_nested_call_does_not_inherit_outer_registry():
    def probe(ctx):
        with pytest.raises(FileNotFoundError):
            run_argv(["outer"], ctx.fs)
        ctx.stdout.write("ok")

    assert execute("outer; outer", MemoryFS(), commands={"outer": probe}) == "okok"
