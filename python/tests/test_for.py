import pytest

from termish import MemoryFS, TerminalError, execute
from termish.parser import ParseError


def test_loop_restores_host_binding_on_fatal_error():
    env = {"x": "original"}

    def observe(ctx):
        ctx.env["seen"] = ctx.env["x"]

    with pytest.raises(TerminalError, match="unbound variable"):
        execute(
            "for x in a b; do observe; echo $MISSING; done",
            MemoryFS(),
            env=env,
            commands={"observe": observe},
        )
    assert env == {"x": "original", "seen": "a"}


def test_malformed_loop_does_not_run_earlier_commands():
    fs = MemoryFS()
    with pytest.raises(ParseError):
        execute("touch before; for x in a; do echo hi; done &&", fs)
    assert execute("ls", fs) == ""
