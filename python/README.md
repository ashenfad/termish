# termish 📺

Virtual terminal with shell-like commands over a pluggable filesystem.

Parses and executes shell scripts (pipelines, redirects, semicolons) against any object that implements the `FileSystem` protocol. Zero runtime dependencies. Pure Python.

This is the Python package. Its TypeScript counterpart, [`@agex-ts/termish`](https://github.com/ashenfad/termish/tree/main/ts), lives in the [same repository](https://github.com/ashenfad/termish) and runs the same shared cases.

## Features

- **Shell parser** -- pipes, redirects (`>`, `>>`, `<`, `2>`, `2>>`, `2>&1`), heredocs (`<<EOF`), semicolons, quoted strings, line continuation
- **Variable expansion** -- `$?` (last exit code), `$VAR` / `${VAR}` from an env dict; expands in unquoted and double-quoted contexts, literal in single quotes
- **Binary-safe pipelines** -- pipes and redirects carry bytes, so `cat bin.dat > copy.dat` is byte-identical and `cat file.gz | zcat` works; text decoding happens at each command's own boundary, and the returned transcript is decoded once for display
- **Terminal-faithful transcript** -- stderr diagnostics appear in the returned output when execution continues past a failure (`cmd; next`, `cmd || rescue`), like a real terminal screen; a failure with nothing after it raises `TerminalError`, whose `display_stderr` is what that failure showed on stderr (`""` when it failed silently or its stderr was redirected). Stderr redirects are honored: `2>file` captures, `2>/dev/null` suppresses, `2>&1` merges into the pipe (`cmd 2>&1 | head` works)
- **55 builtins** -- ls, cat, echo, printf, grep, find, sed, awk, tr, sort, uniq, cut, wc, diff, tar, gzip, zip, jq, xargs, test/[, ... (the full list is [below](#builtin-commands))
- **Custom commands** -- inject your own command handlers alongside builtins; injected commands override builtins and compose in pipelines
- **jq engine** -- built-in jq filter parser and evaluator (field access, pipes, functions, conditionals)
- **Pluggable filesystem** -- `FileSystem` is a `typing.Protocol`; any object with the right methods works
- **MemoryFS included** -- in-memory filesystem for testing and lightweight use

## Install

```bash
pip install termish
```

## Quick example

```python
from termish import execute, MemoryFS

fs = MemoryFS()

execute("mkdir -p src", fs)
execute("echo 'def main(): pass' > src/app.py", fs)
execute("echo 'import os' > src/utils.py", fs)

# Pipelines work
output = execute("grep -r 'def' src | wc -l", fs)
print(output)  # 1

# jq works
execute('echo \'{"name": "alice", "score": 42}\' > data.json', fs)
output = execute('jq -r ".name" data.json', fs)
print(output)  # alice
```

## Calling one command from Python

Use `run_argv` when you already have individual arguments and need separate
output streams. Arguments are literal, including wildcards and dollar signs.

```python
from termish import MemoryFS, run_argv

reply = run_argv(["grep", "-F", "$HOME"], MemoryFS(), stdin=b"$HOME\nother\n")
assert (reply.returncode, reply.stdout, reply.stderr) == (0, b"$HOME\n", b"")
```

Pass `commands=` and `env=` as needed. Each call uses its own command
table and a copy of the environment. The filesystem, including its working
directory, is shared with the caller. A missing command raises
`FileNotFoundError`. A nonzero exit preserves the command's output.

## Pipeline status

Pass `pipefail=True` to `execute` or `execute_script` to run downstream
commands after a command fails and keep the rightmost nonzero exit code.
That status controls `$?`, `&&` and `||`. Expansion and redirect errors can
still stop execution. The option applies to one invocation.

```python
execute("false | cat; echo $?", fs)                 # "0\n"
execute("false | cat; echo $?", fs, pipefail=True)  # "1\n"
```

## Variables

`$?` expands to the last pipeline's exit code. `$VAR` / `${VAR}` read from
an optional env dict, which is shared with command handlers via `ctx.env`
-- mutations persist across commands (and across `execute()` calls if you
reuse the dict):

```python
output = execute('cat /missing; echo "exit=$?"', fs)
print(output)  # exit=1

env = {"NAME": "alice"}
output = execute("echo hello $NAME", fs, env=env)
print(output)  # hello alice
```

An unset variable stops the script with `NAME: unbound variable`, as
under bash's `set -u`. For example,
`rm -r $DIR/x` must never run as `rm -r /x`. `${NAME:-word}` and
`${NAME-word}` give a default for one that may be unset. `$PWD` is
always the current directory; a host should pass `HOME`. Single quotes
suppress expansion (`'$?'` stays literal). Heredoc bodies are never
expanded.

Braces expand before variables and globs, as in bash: `{a,b}` lists
(`mkdir -p src/{lib,test}`) and `{1..3}`, `{a..e}`, `{01..10}`,
`{1..10..2}` sequences. A brace with nothing to expand (`{}`, `{x}`)
stays literal, so `find -exec cmd {} \;` keeps its `{}`.

`if [ -f input.json ]; then cat input.json; else echo missing; fi` runs
the first branch whose condition succeeds. Add `elif COMMANDS; then COMMANDS;`
before the optional `else` for more checks. Each condition and body can
contain command lists and pipelines. Only selected commands expand their
arguments. The selected body's final status becomes the status of the
conditional. If no branch runs, the status is zero. Conditionals can nest
up to 16 levels. Place pipes and redirects inside the conditional.

`for f in *.txt; do echo "$f"; cat "$f" | head -3; done` expands the
list once, then runs the body for each value. Newlines can replace
semicolons. An empty list succeeds. Otherwise the last body status wins.
The loop restores any previous binding of `f`, including on failure.
Loops can nest up to 16 levels.
Each loop reserves its full list from a shared budget of 10,000
iterations per script. Exceeding the budget stops the script before
that loop runs. Put pipes and redirects inside the body.
The loop variable can shadow an outer one. `break`, `continue` and
binding `PWD` are unsupported.

Use standalone `NAME=value` to bind a variable until the script exits,
including in subsequent commands and loop iterations. The loop variable
still resets on each iteration and is restored when the loop ends.
Assignments restore the caller's previous bindings even on failure.
Assign one name at a time, excluding `PWD`. Prefix assignments, pipes
and redirects on the assignment itself are unsupported.

```sh
for d in monday tuesday; do
  f=$(ls $d/*.json | head -1) && echo "$(cat "$f")"
done
```

`$(...)` runs one Termish pipeline as a whole argument or assignment value.
Use it bare or double-quoted. The result is one literal UTF-8 value, even
when empty. Trailing newlines are removed. Captures over 1 MiB before
trimming fail. Each assigned value also has a 1 MiB limit after expansion.
Stderr follows normal routing. A failed capture skips
the consuming command or assignment and propagates its status. The
pipeline inherits `pipefail`, injected commands and the filesystem.
File changes persist, while environment and cwd changes stay local.
Nested captures, command lists, embedded substitutions such as
`"prefix$(pwd)"`, and captures in command names, loop lists and
redirect targets are unsupported.

Arithmetic `$((...))`, background jobs (`&`, and bash's `&>`), here-strings
(`<<<`), tab-stripping heredocs (`<<-`) and other shell control flow (`;;`
included) are not supported, and each is a `ParseError` that says what
to use instead, as is an unterminated quote. A script
whose command position holds `while`, `until`, `case`,
one of their partners (`do`, `done`, `esac`), or a function definition (`function f { ... }`,
`f() { ... }`) raises a `ParseError` naming the word -- one per block,
rather than reporting each word as a missing command. Every unsupported
construct in a script is reported at once, each with its line and
column (`line 2, col 6: arithmetic expansion $((...)) is not
supported; ...`), and nothing runs. Use `xargs` or `find -exec` to iterate and `&&` / `||` for
conditionals, and inject anything more involved as a custom command.
Only command position counts: `echo for`, `grep -r done .`, a file
named `for`, and quoted `'for'` are all ordinary words. Quoting is
the way to run a custom command whose name collides with a keyword;
a backslash does not do it here (`\for` is still `for`), where bash
would accept either.

Expansions are **never field-split** -- this is zsh's behavior, not
bash's, and it's deliberate: a value with spaces stays one argument
(`grep $PAT file` with `PAT="a b"` searches for `a b`), and a
multi-word command name is a visible `command not found` rather than a
silent re-parse. An empty-expanding command word shifts away
(`$EMPTY echo hi` runs `echo hi`), also as in zsh.

## Custom commands

Inject your own commands via the `commands` parameter. They receive a `CommandContext` and compose naturally with builtins in pipelines:

```python
from termish import execute, MemoryFS, CommandContext, CommandResult

def greet(ctx: CommandContext) -> CommandResult | None:
    name = ctx.args[0] if ctx.args else "world"
    ctx.stdout.write(f"hello {name}\n")
    return None

fs = MemoryFS()
output = execute("greet alice | wc -c", fs, commands={"greet": greet})
print(output)  # 12

# Injected commands override builtins with the same name
```

An injected command can describe itself with a `description` string attribute on its handler (`greet.description = "say hello"`); `help` lists it with that line, beside the builtins.

All commands — builtin and injected — use the same `CommandContext` signature. See `CommandContext`, `CommandResult`, and `CommandFunc` in `termish.context` and `termish.errors`.

`ctx.stdin` and `ctx.stdout` are text streams over the bytes the pipeline carries: `ctx.stdout.buffer.write(data)` emits bytes that reach the next stage or a `> file` redirect unchanged, and `ctx.stdin.buffer.read()` consumes them unchanged. Flush the text side before switching to `.buffer` on the same stream.

## FileSystem protocol

Any object implementing these 16 methods works with termish -- no inheritance required:

```python
class FileSystem(Protocol):
    def getcwd(self) -> str: ...
    def chdir(self, path: str) -> None: ...
    def read(self, path: str, offset: int = 0, size: int = -1) -> bytes: ...
    def write(self, path: str, content: bytes, mode: str = "w") -> None: ...
    def exists(self, path: str) -> bool: ...
    def isfile(self, path: str) -> bool: ...
    def isdir(self, path: str) -> bool: ...
    def stat(self, path: str) -> FileMetadata: ...
    def mkdir(self, path: str, parents: bool = False, exist_ok: bool = False) -> None: ...
    def makedirs(self, path: str, exist_ok: bool = True) -> None: ...
    def remove(self, path: str) -> None: ...
    def rmdir(self, path: str) -> None: ...
    def rename(self, src: str, dst: str) -> None: ...
    def list(self, path: str = ".", recursive: bool = False) -> list[str]: ...
    def list_detailed(self, path: str = ".", recursive: bool = False) -> list[FileInfo]: ...
    def glob(self, pattern: str) -> list[str]: ...
```

`read` takes an optional byte range. `read(path)` returns the whole file, exactly as before; `read(path, offset, size)` returns at most `size` bytes starting at `offset`, with `size=-1` meaning "to the end". A read at or past the end of the file returns `b""`, and one that runs past the end is truncated rather than raising. A backend that can fetch a range -- a real file, an HTTP endpoint that answers 206, a block store -- can then serve a caller that wants a parquet footer without moving the parquet.

Whether `write` creates missing parent directories is up to the filesystem; termish doesn't check the parent itself. `MemoryFS`, and monkeyfs's `VirtualFS` and `IsolatedFS`, create them, so `echo x > new/dir/f` succeeds where bash fails with `No such file or directory`. The TypeScript package's filesystems refuse such a write, as bash does.

### Conformance

```python
from termish.fs import check_filesystem

check_filesystem(MyFS())   # raises AssertionError, or returns None
```

`check_filesystem` takes an empty filesystem and exercises all sixteen methods, including the ranged read, append mode on `write`, and the `FileInfo.path` convention; it works relative to whatever `getcwd()` reports and removes what it created. A wrong answer is an `AssertionError` naming the method; a method that raises on a valid call raises through with the backend's own traceback, since that points at the failing line and an assertion would not. There is no test framework involved, so a backend author outside termish can run it from a script. A backend that accepts `offset` and `size` and discards them is what it is mainly there to catch: whole-file reads still return the right bytes, so nothing else notices.

## Part of the agex stack

termish provides shell commands for AI agents in [agex](https://github.com/ashenfad/agex), operating over virtual filesystems from [monkeyfs](https://github.com/ashenfad/monkeyfs).

## Compatible filesystems

[monkeyfs](https://github.com/ashenfad/monkeyfs) `VirtualFS` and `IsolatedFS` both satisfy the termish `FileSystem` protocol and can be passed directly to `execute()`.

That is not a coincidence, and it is a promise: termish's `FileSystem` protocol and monkeyfs's backend protocol are the same sixteen methods with the same signatures, ranged `read` included. `open()` is what monkeyfs provides *over* a backend -- termish never asks for it. The agreement is a convention enforced by tests on both sides rather than a shared import: a common package would cost both libraries their zero-dependency line for twenty lines of protocol.

## Builtin commands

| Category | Commands |
|----------|----------|
| Filesystem | `pwd`, `cd`, `mkdir`, `rmdir`, `ls`, `touch`, `cp`, `mv`, `rm`, `basename`, `dirname` |
| I/O | `echo`, `printf`, `cat`, `head`, `tail`, `tee` |
| Search | `grep`, `find` |
| Text | `wc`, `sort`, `uniq`, `cut`, `sed`, `awk`, `tr`, `seq`, `paste`, `comm`, `rev` |
| Diff | `diff` |
| Archive | `tar`, `gzip`, `gunzip`, `zcat`/`gzcat`, `zip`, `unzip` |
| Meta | `xargs`, `which`, `command`, `type`, `help` |
| JSON | `jq` |
| Inspection | `file`, `stat`, `du`, `realpath`, `md5sum`, `sha256sum` |
| Time | `date` |
| Control | `true`, `false`, `test` / `[` |

## Development

From the repository root:

```bash
uv run --extra dev pytest
```
