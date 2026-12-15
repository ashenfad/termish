# termish 📺

A virtual terminal for agents: it parses shell scripts and runs them, with
builtin commands, against a filesystem you supply. The builtins reach
only that filesystem, never a real shell or the host's files; commands
you inject are your own code and reach whatever you let them.

```sh
mkdir -p src/{lib,test} && echo 'hello' > src/lib/a.txt
grep -rn hello src | wc -l
find src -name '*.txt' | xargs cat 2>/dev/null || echo none
```

Two packages, from this repository:

| Package | Install | Docs |
|---|---|---|
| Python | `pip install termish` | [python/README.md](python/README.md) |
| TypeScript | `npm install @agex-ts/termish` | [ts/README.md](ts/README.md) |

Both read the same bash subset and behave alike, which the shared cases in
[`cases/`](cases) check by running every script through both.
Python's filesystem protocol is synchronous; TypeScript's is async.

## The shell

- **Pipelines and lists:** `|`, `;`, `&&`, `||`, with exit codes and `$?`.
  Hosts can enable `pipefail` per call to keep the rightmost nonzero
  status even when the last command succeeds.
- **Conditionals** run the first matching branch, as in
  `if [ -f input.json ]; then cat input.json; else echo missing; fi`.
  Add `elif` branches as needed. With no match and no `else`, the status
  is zero. Otherwise the selected body's final status wins. Nest up to
  16 levels and put pipes and redirects inside the conditional.
- **For loops** expand the list once, then run a command list for each
  value, as in `for f in *.txt; do echo "$f"; cat "$f" | head -3; done`.
  The binding is local to the loop. Loops can nest up to 16 levels.
  Each loop reserves its full list from a shared budget of 10,000
  iterations per script. Exceeding the budget stops the script before
  that loop runs. Put pipes and redirects inside the body.
- **Assignments** like `f=$(ls *.json | head -1)` bind one name for the
  rest of the script. They restore the previous binding on exit. Use
  standalone `NAME=value` without pipes or redirects. `PWD` is read-only.
- **Command substitution** runs one pipeline as a whole argument or
  assignment value, as in `echo "$(cat "$f")"`. The result is one literal
  value even without quotes. See the package docs for limits.
- **Redirects:** `>`, `>>`, `<`, `2>`, `2>>`, `2>&1`, `/dev/null`, and
  literal heredocs (`<<EOF`). Pipes and redirects carry bytes, so binary
  files survive.
- **Expansion:** `$NAME`, `${NAME}`, `${NAME:-word}` from an environment
  the host passes (an unset variable is an error, as under `set -u`),
  brace lists and sequences, and globs as bash expands them (`**`
  included). Values are never split into words.
- **Over 50 builtins:** files, text (`grep`, `sed`, `awk`, `sort`, ...),
  archives, checksums, `find`, `xargs`, `test`, and `help`, which lists
  them all. Python also has `jq`.
- **Your own commands** run beside the builtins, override them by name,
  and compose in pipelines.
- **Refused, with advice:** `while`, `until`, `case`, functions and `$((...))` are parse errors that name the line and column
  and point at `xargs`, `find -exec` or `&&` / `||`. Nothing runs.

### Formatting dates

Plain `date` prints the local time. Use `-u` for UTC. With `-d STRING` or
`--date=STRING`, input and output default to UTC. For example,
`date -d 2025-01-01T00:30:00+01:00 -I` prints `2024-12-31`.

- Use `YYYY-MM-DD` for midnight, or add a space or `T` and `HH:MM[:SS]`.
  Times accept `Z` or an offset such as `-0500` or `+05:30`.
- `@-1` means one second before the Unix epoch. Seconds must be integers.
- `yesterday`, `tomorrow`, `'+7 days'` and `'-1 day'` shift the current
  time by whole 24-hour periods. Numeric shifts require a sign.

Dates must fall in years 0001 through 9999. Other expressions and
setting the clock are unsupported.

## Filesystems

A filesystem is any object with termish's small protocol: reads, writes,
directories, listings and a cwd. Each package ships an in-memory one and a
conformance kit for checking your own; TypeScript adds a host-directory
adapter (`RealFS`) and a kvgit worktree adapter (`KvgitFS`). Python's
protocol matches [monkeyfs](https://github.com/ashenfad/monkeyfs)
backends.

Whether writing into a missing directory creates it is the filesystem's
call, not the shell's: TypeScript's adapters refuse, as bash does, while
Python's `MemoryFS` and monkeyfs's backends create it.

## Development

```bash
uv run --extra dev pytest                 # Python, from the root
cd ts && pnpm install && pnpm test        # TypeScript
```

A release publishes both packages at one version: see
[`.github/workflows/publish.yml`](.github/workflows/publish.yml).

MIT licensed.
