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


def test_nested_failure_restores_bindings_and_next_script_has_a_fresh_budget():
    fs = MemoryFS()
    env = {"x": "original"}
    with pytest.raises(TerminalError, match="more than 10000 iterations"):
        execute(
            "for x in a; do for y in b; do x=changed; "
            "for z in {1..9999}; do echo no; done; done; done",
            fs,
            env=env,
        )
    assert env == {"x": "original"}
    assert execute("for x in {1..10000}; do true; done", fs, env=env) == ""
