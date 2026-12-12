"""Injected commands and per-call isolation, alongside cases/pipefail.json."""

import pytest

from termish import CommandResult, MemoryFS, TerminalError, execute


def fail(ctx):
    status, text, *warnings = ctx.args
    ctx.stdout.write(text)
    return CommandResult(int(status), "".join(warnings))


def test_pipefail_is_local_to_the_invocation():
    fs = MemoryFS()
    commands = {"fail": fail}
    script = "fail 7 'two words' | tr a-z A-Z"
    with pytest.raises(TerminalError) as caught:
        execute(script, fs, commands, pipefail=True)
    assert caught.value.partial_output == "TWO WORDS"
    assert caught.value.exit_code == 7
    assert caught.value.display_stderr == ""
    assert execute(script, fs, commands) == "TWO WORDS"


def test_rightmost_status_and_diagnostic_routing():
    def run(script):
        return execute(script, MemoryFS(), {"fail": fail}, pipefail=True)

    assert run("fail 7 data warning | tr a-z A-Z || echo $?") == "warning\nDATA7\n"
    assert run("fail 7 data warning 2>err | tr a-z A-Z || cat err") == "DATAwarning\n"
    assert run("fail 7 data warning 2>&1 | tr a-z A-Z || echo $?") == "DATAWARNING\n7\n"
    assert run("fail 7 x | fail 9 y | cat || echo $?") == "y9\n"


def test_a_raised_error_keeps_partial_output():
    def broken(ctx):
        ctx.stdout.write("partial")
        raise RuntimeError("oops")

    assert (
        execute(
            "broken 2>err | tr a-z A-Z || cat err",
            MemoryFS(),
            {"broken": broken},
            pipefail=True,
        )
        == "PARTIALbroken: execution error: oops\n"
    )
