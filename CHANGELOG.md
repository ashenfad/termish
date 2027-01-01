# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.10.1] - 2027-01-01

### Fixed
- Both shells now honor every `grep --include`, `--exclude` and `--exclude-dir` pattern. Previously only the last of each was used. For example, `grep -r TODO src --include='*.js' --include='*.ts'` searches both JavaScript and TypeScript files. Exclusions still take precedence.

## [0.10.0] - 2026-12-23

### Changed
- **`diff` exits as GNU's does, in both shells:** 0 when the inputs match, 1 when they differ, 2 for trouble such as a missing file. It exited 0 for a difference, so `diff -q x y >/dev/null && echo same || echo differs` said `same` of files that differ. Its output is written as before and exit 1 shows no error message, but a script that ends with a `diff` that finds a difference now raises `TerminalError`, as one ending in a `grep` with no match does, with the diff in its partial output.

### Fixed
- **`diff` reports files that differ only in bytes that aren't UTF-8,** with `-i`, `-w`, `-b` and `-B` too. It took them for the same. Its output still shows each as U+FFFD. TypeScript `diff` now also sees a byte order mark, and `diff -r` fails on a directory it can't list rather than reading it as empty.
- **`diff -w` ignores CRLF line endings in both shells, and TypeScript `diff -b` ignores trailing whitespace,** as GNU's do.
- **xargs and `find -exec` keep the output of a command that fails,** and xargs goes on past one that fails without a diagnostic, as `diff` does for a difference and `grep` for no match, then exits with the first such status. Both dropped the output, and xargs stopped there. A failure with a diagnostic still stops it.

## [0.9.0] - 2026-12-18

### Added
- Python callers can run one command with `termish.run_argv` using literal
  arguments and byte input. The result keeps the exit status, stdout and
  stderr separate. The TypeScript API is unchanged.

## [0.8.0] - 2026-12-15

### Added
- Both shells accept `date -d STRING` and `date --date=STRING` for ISO dates and times, Unix seconds and relative day shifts. Parsing and formatting default to UTC with these options.
- `for` loops can nest up to 16 levels. Each loop reserves its values from a shared budget of 10,000 iterations per script. Inner bindings restore the outer value on exit.

## [0.7.0] - 2026-12-13

### Added
- Both shells support script-local standalone assignments and `$(pipeline)` as a whole argument or assignment value. Each capture accepts up to 1 MiB of stdout.

### Changed
- Parsed command arguments can now include a `Capture` node. The arguments passed to handlers remain strings.
- Quoted variable expansion preserves escaped quotes inside JSON values.

### Fixed
- Both shells recognize POSIX character classes in grep and preserve spaced digits before redirections.

## [0.6.0] - 2026-12-12

### Added
- Python and TypeScript both support `if`, `elif`, `else` and `fi`, with up to 16 nested conditionals.
- Use `for … in …` to iterate over expanded words and paths. A loop accepts up to 10,000 values. Nested loops, `break` and `continue` remain unsupported.
- `find -prune` skips subtrees during traversal. The walk avoids following linked subdirectories back into their ancestors.

## [0.5.0] - 2026-12-11

This is the first joint release of `termish` on PyPI and `@agex-ts/termish` on npm.
Python advances from 0.2.5 and TypeScript from 0.4.0. Both now use the same
version and run the shared shell cases in this repository.

### Added
- **Opt-in `pipefail` in Python and TypeScript** keeps downstream commands running after a command fails and gives the pipeline the rightmost nonzero status. The default behavior is unchanged.
- **TypeScript `rmdir`** removes empty directories as GNU's does: `-p` for the parents it leaves empty, `--ignore-fail-on-non-empty`, GNU's messages, and never the root (#27).
- **TypeScript `type`** says what each command is: `echo is a shell builtin`, or a host command; exit 1 for a name not found (#30).
- **Python `rmdir` and `type`,** as TypeScript's (#27, #30).
- **TypeScript `compileGlob` and `globMatch` take `{ pathname: false }`,** under which `*` and `?` match `/`, as `fnmatch` does without `FNM_PATHNAME`.

### Changed
- **`command -v` passes over a missing name in silence, as bash's does,** and `command -v`/`-V` exit 1 only when no name exists; `command -V` says `a shell builtin`.
- **Python `mv` of a directory onto a file says `cannot overwrite non-directory`,** as GNU's does.
- **TypeScript `printf` is C's, as bash runs it.** Flags, width, precision and `*`; `d i u o x X` as 64-bit integers; `e E f F g G`; `s c b q`. A bad number prints its numeric prefix and fails; an unknown conversion fails rather than printing as text.
- **TypeScript `find` lists its starting points** (at depth 0), takes several, reports a missing one, and under `-delete` or `-depth` walks a directory's contents before it; a failed `-delete` is reported.
- **TypeScript `find -size` counts units rounded up**, as GNU does, so `-size -1` is only an empty file; `b` and `w` units added.
- **TypeScript refuses an unterminated quote, `;;` and `<<<`** with parse errors, where it ran them.
- **Python `printf` is C's, as bash runs it,** where it took only `%s %d %i %c`: the same flags, widths, precision, conversions and number handling as TypeScript's.
- **Breaking: Python `find` names entries from the starting point as typed** (`find .` gives `./a`), lists the starting point, takes several, honours `-maxdepth` and `-mindepth` under `.`, walks depth-first under `-delete` or `-depth`, reports a failed `-delete`, and counts `-size` in units rounded up.
- **Python refuses `&`, `&>`, `;;`, `<<<` and `<<-`** with parse errors, where `&` and `;;` ran as words; an unterminated quote is reported at its line and column.
- **Python `mv` moves several sources into a directory.**
- **Python `ls` names a directory's entries relative to it** under `-l`, `-F`, `-S` and `-t`; **Breaking:** a missing path exits 2, as in GNU.
- **Python `tar -t` lists a directory with a trailing slash.**
- **Python error messages read as GNU's:** no `[Errno N]` or absolute paths, `missing operand` and `invalid value for -n` rather than argparse's wording, `cd: PATH: No such file or directory`, and parse advice says "in code" rather than naming a host tool.
- **`printf` takes an empty argument as 0**, without a diagnostic, as bash does.
- **An operand too many is `extra operand 'X'`** in TypeScript (and Python's `uniq`), and **TypeScript `tail -n` reports a bad count as such**, not as a file it couldn't open.
- **The TypeScript conformance kit checks rename collisions and `mkdir` with `parents` through a file.** An adapter must refuse them and leave both sides untouched.

### Fixed
- **TypeScript `RealFS` refuses links that lead outside its root.** Paths resolve one component at a time and are refused with `EACCES` when they land outside; `remove` and `rename` act on a link itself.
- **TypeScript `RealFS` can be rooted at `/` or at a Windows path** (`C:\work`).
- **TypeScript `KvgitFS` refuses `mkdir -p` through a file and colliding directory renames** (`ENOTDIR`, `ENOTEMPTY`, `EINVAL`, and `EISDIR` for a file onto a directory), as `MemoryFS` does.
- **TypeScript `MemoryFS` and `KvgitFS` refuse to move the root** (`EINVAL`); `MemoryFS` reported success.
- **TypeScript: a single-quoted word may end in `$`.** `grep 'foo$'` matched nothing, as `$'` in quoted text was read as a replacement pattern; `xargs -I` and `find -exec` items had the same flaw.
- **TypeScript `tar` reads relative paths from the current directory,** or from `-C`'s, rather than from `/`.
- **TypeScript `ls` names entries relative to the directory listed** under `-l`, `-F`, `-S` and `-t` (`x.py`, not `./x.py` or `d/x.py`).
- **TypeScript `find -path` lets `*` and `?` match `/`,** so `d/sub*` reaches below `d/sub`.
- **TypeScript `diff -c` marks changed lines with `!`,** and a side with nothing removed or added shows only its range, as GNU does.
- **Python `grep` takes options after the pattern or a file** (`grep -rl x --include='*.py' .`).

## [0.2.5] - 2026-10-22

### Added
- **`help sed` lists what sed reads and what it doesn't.** Options, addresses, commands, `s` flags and replacement escapes, the one-line-at-a-time rule, and the GNU constructs left out.

### Changed
- **sed names what it doesn't support.** `{...}` blocks, `!`, `first~step`, `addr,+N`, `0,/RE/`, hold space, `n N P D`, branches, `s` flags beyond `g i p`, and `-i` with a backup suffix (`-i.bak`, BSD's `-i ''`) each fail with a message naming the construct and pointing at `help sed`, rather than `unknown command`.
- **A sed pattern that would span lines is an error.** A newline in an `s` or address pattern (`\n` outside `[...]`, or a literal one) never matches when lines are edited one at a time, so it fails rather than silently changing nothing.

### Fixed
- **sed ends a line only at `\n`.** A form feed, a lone `\r` and the other characters `str.splitlines` breaks at are ordinary characters, as in GNU sed, rather than line ends that `-i` wrote back as newlines.
- **sed's replacement escapes.** `\0` is the whole match and any other escaped character stands for itself (`\$` is `$`), where `\q` failed with a Python regex error.
- **sed allows spaces between an address and its command** (`1 d`, `/x/ p`).
- **`help awk` shows awk's usage**, as termish-ts does.
- **`sed -in` no longer empties the file.** GNU and BSD read `-in` as `-i` with the backup suffix `n`; it was taken as `-i -n`, so the in-place write left the file empty. Any `-iSUFFIX`, letters included, is now refused, and `--` ends the scan, so a file named `-i.bak` can follow it.

## [0.2.4] - 2026-10-20

### Added
- **`TerminalError.display_stderr`.** The stderr a terminal would show for the failure: the final command's diagnostic, or `""` when it failed silently or its stderr was redirected (`2>&1`, `2>/dev/null`, `2>file`).
- **Brace expansion.** `{a,b}` lists and `{1..3}`, `{a..e}`, `{01..10}`, `{1..10..2}` sequences expand before variables and globs, as in bash; a brace with nothing to expand (`{}`, `{x}`) stays literal.
- **`$PWD`, and defaults.** `$PWD` is always the current directory, and `${NAME:-word}` / `${NAME-word}` give a default for a variable that may be unset.
- **Small commands:** `date`, `seq`, `du`, `stat`, `realpath`, `paste`, `comm`, `rev`, `md5sum`/`sha256sum`, `which`, `command` and `help`, which lists every command (an injected one's too, by its `description`) and shows how one is used.
- **awk**: a bounded awk with its own lexer, parser and interpreter (patterns, fields, arrays, `printf`, `sub`/`gsub`/`split`/`match` and the usual builtins); `getline`, `system()`, `rand()`, user-defined functions and pipes in `print` are refused by name.

### Changed
- **Breaking: an unset variable is an error.** `$NAME` with `NAME` unset stops the script with `NAME: unbound variable`, as under bash's `set -u`, so `rm -r $DIR/x` never runs as `rm -r /x`; hosts should pass `HOME`.
- **Parse errors say where, all at once.** Each gives its line and column, every unsupported construct in a script is reported in one error, and `$((...))` and `NAME=value` get messages of their own.

### Fixed
- **A failed command's name appears once.** A command whose stderr already starts with its name (`ls: cannot access ...`) no longer fails with `ls: ls: cannot access ...`; stderr without the name still gets it.
- **An escaped operator, glob or quote is a literal.** `\;` no longer ends a command (so `find -exec cmd {} \;` works) and `\*` no longer globs, as in bash.

## [0.2.3] - 2026-10-13

### Added
- **An optional `read_many(paths) -> dict[str, bytes]` on a filesystem** (#32). It reads several whole files at once, each path as given to its bytes, and leaves out a path that is not a file (missing, or a directory) rather than raising. It is not part of the `FileSystem` protocol, so a filesystem without it still passes `isinstance`. Keys are the paths exactly as given, relative ones included: `grep` looks its own paths up in the answer, and drops a batch keyed any other way to read file by file. `MemoryFS` has it, and `check_filesystem` checks it, keys included, on a filesystem that has it. monkeyfs's `VirtualFS`, `IsolatedFS` and `MountFS` already offer it.

### Changed
- **`grep -r` reads a tree in batches, and no longer asks about each entry** (#32). It listed the tree, called `isdir` on every entry to drop the directories, then called `read` once per file: about 2N calls for N files, each a round trip on a filesystem that fetches remotely, such as a mount over a document store. Now, when the filesystem has `read_many`, the files are read 256 at a time, one call per batch, and a directory drops out because `read_many` leaves it out of its answer. A tree of 100 files in 10 directories takes 3 calls rather than 212. Without `read_many`, each entry is read and `isdir` is asked only of an entry whose read failed, which is a directory in the usual case. The batches keep a large tree from being held in memory all at once. Output, labels, filters and exit statuses are as before. One difference: with `read_many`, a listed file that is gone by the time it is read is skipped as a directory is, where it was an error.
- **xargs and `find -exec` show their commands' stderr as their own** (#31). A command that succeeded with a warning on stderr showed it when run directly, but xargs dropped it, and `find -exec` wrote it into find's stdout, where it went down the pipe or into a redirect with the output. Both now return it as their own stderr: shown, never piped on. `find -exec` also reports a failing command's diagnostic instead of swallowing it; a failed `;` command still only makes its test false, while a failed `+` batch makes find exit 1, as GNU find does.

### Fixed
- **A failing command's output follows its redirect** (#31). What a command wrote before it failed went to the transcript even when it had a `>` or `>>` target. As in bash, it now goes to the target (`cat a missing > out` writes a's content to `out`), or nowhere for `/dev/null`, and to the transcript only without a redirect. The `0` that `printf '%d' abc > f` substitutes now lands in `f`.
- **Comments start where bash starts them** (#31). A `#` starts a comment when it is unquoted, unescaped and begins a word: at the start of a line, or after whitespace or an operator character. The `$(...)` check ran before comments were dropped, so `echo hi # $(pwd)` was refused; the heredoc scanner missed a comment after an operator, so `echo hi;# <<EOF` failed as an unterminated heredoc; and a `#` inside a word started a comment, so `echo a#b` printed `a` and a URL lost its fragment. A quote in a comment is inert now too: the apostrophe in `# don't` used to swallow the next line. An escaped `\$(` is a literal, not a refused substitution.
- **An unquoted `\$` stays a literal `$`** (#31). The tokenizer dropped the backslash before expansion saw it, so `echo \$NAME` expanded `$NAME`, and `a\\\\b` collapsed twice to `a\b`. Both now read as in bash. A quote after an even run of backslashes opens, too, where it used to be read as escaped: `echo \\'$NAME'` prints `\$NAME`, as in bash.
- **A relative `**/` never names the root** (#31). `echo **/` printed `/` ahead of the directories; it now prints only the directories below the working directory, as bash does.
- **`\<` and `\>` keep to the start and end of a word** (#31). Both became `\b`, which matches either edge, so `grep '\>foo'` matched `foo`. They now become `\b(?=\w)` and `\b(?<=\w)`, as GNU documents them.
- **MemoryFS never makes a path both a file and a directory** (#31). `write("/f/child")` with `/f` a file made `/f` a directory as well, and `makedirs`, `mkdir -p` and `rename` had the same hole. A path below a file now raises `NotADirectoryError`, and one below a missing directory `FileNotFoundError` where the method doesn't create it (`write` and `makedirs` still create missing directories). `write` onto a directory raises `IsADirectoryError`, `makedirs` onto a file `FileExistsError`, and `rename` follows rename(2): a file doesn't replace a directory nor a directory a file, a directory replaces only an empty one, and never moves into itself. `mv a.txt dir` now moves the file into an existing directory, as `mv` does, where it used to make `dir` a file as well.

## [0.2.2] - 2026-10-04

### Fixed
- **Globs expand as bash expands them** (#28). An unquoted word with `*`, `?` or a `[...]` class is now matched one path segment at a time:
  - `*`, `?` and classes never cross `/`: `a/*` names the entries directly under `a`, directories included. It used to reach into every subdirectory.
  - Matches keep the word's form: a relative pattern gives relative paths. They used to come back absolute.
  - A name starting with `.` matches only a pattern segment that starts with `.`.
  - `**` matches zero or more directories; a final `**` names everything below, files included. A trailing `/` matches directories only.

  A word that matches nothing stays as typed. The expansion goes through the filesystem's `list`, `isdir` and `exists`, not its own `glob`, so every filesystem expands the same way, including one that holds directories only implicitly. Brackets are now part of a word, so `a/[bc]*` is one word; `[ -f x ]` still parses as before.
- **`ls` lists operands as GNU's does** (#28). File operands come first, without headers, ordered as entries are (by name, or by size or time under `-S` or `-t`, reversed under `-r`). Then each directory follows, by name, under a `dir:` header when there's more than one operand, with blank lines between groups. A missing operand is reported on stderr while the rest are still listed, with exit status 2. A file operand used to get a `path:` header and its own path repeated under it, so `ls app/assets/*` listed every file twice.

## [0.2.1] - 2026-10-03

### Added
- **`test` and `[`** (issue #23). Agents write `[ -f x ] && ...`, `test -d out || mkdir out` and `[ -z "$VAR" ]`, and each was `command not found`, which a real-bash rung does not say. The POSIX subset is implemented:
  - file tests `-e` `-f` `-d` `-s` `-r` `-w` `-x`;
  - string tests `-z` `-n`, `=` (and bash's `==`) `!=`, and a bare string, true when it is not empty;
  - integer tests `-eq` `-ne` `-lt` `-le` `-gt` `-ge`;
  - `!`, `-a`, `-o` and parentheses, with POSIX's reading of one to four arguments by their count.

  True exits 0, false exits 1 silently, and a malformed expression, a missing `]` or a non-integer operand exits 2 with a diagnostic, as in bash; nothing reaches stdout. The filesystem has no permission bits, so `-r` and `-w` are true for any path that exists, and `-x` is true for a directory and false for a file. Not supported: `[[ ]]`, `-nt`/`-ot`, `-L` and pattern matching. The parse error for `if` now says to test with `[ ... ]` and branch with `&&` and `||`.

### Changed
- **grep and sed read POSIX basic regexes without `-E`, as GNU's do.** A pattern went to Python's `re` unchanged, so the BRE agents write meant something else: `\+`, `\?` and `\{n\}` read as literal characters, and `sed 's/a\+/X/'` matched nothing and still exited 0. `\(...\)` groups failed ("invalid group reference"), and a bare `(` was a syntax error rather than a parenthesis. Only grep's `\|` was translated. Now, without `-E` (grep also skips `-F`), a pattern is read as BRE, in sed's `s///` and its `/re/` addresses as well as in grep:
  - `\( \) \{ \} \| \+ \?` are operators, and their bare forms are literal characters.
  - A leading `*` is literal, `^` and `$` anchor only at the ends, and `\<` / `\>` are word boundaries.
  - Back-references `\1`-`\9` work, and so does every `-E` form, which passes through untouched.

  This changes what some patterns mean. Without `-E`, a bare `|`, `+`, `?` or `( )` used to work as an operator and is now a literal character, as in GNU: `grep 'a|b'` looks for the text `a|b`. Use `\|` or `-E`.
- **grep exits 1 when nothing matches**, and 2 on an error such as a bad pattern or a missing file. It used to exit 0 either way, so `grep ... || ...` and `$?` could not tell. `-c` prints `0` and exits 1. `-q` follows the same rule. `-L` succeeds when it names a file.
- **A silent failure before a pipeline's last stage no longer stops it**, as in bash without `pipefail`: the pipeline's status is its last stage's. `grep x f | wc -l` prints `0` where there is no `x`, and `false | wc -l` prints `0`. A command that fails with a diagnostic, like `cat /missing`, still stops the pipeline.

### Fixed
- **`>/dev/null` discards.** Only `2>/dev/null` did: `>` and `>>` wrote a file named `/dev/null` into the filesystem, so a command an agent silenced left that file behind, where every later listing, status and diff of the tree found it -- one agent's commit swept it in with its work. Output redirected to `/dev/null` is now dropped, and `< /dev/null` reads as empty input, as in bash, rather than failing on a file that is not there. No redirect to `/dev/null` touches the filesystem.

## [0.2.0] - 2026-09-20

### Added
- **`printf`** builtin -- `printf FORMAT [ARGUMENT]...` with `%s`, `%d`/`%i`, `%c` and `%%`, backslash escapes in FORMAT (`\n`, `\t`, `\r`, `\\`, `\a`, `\b`, `\f`, `\v`, `\"`, `\'`, and octal `\0ooo` / `\ooo`), and POSIX format reuse: the format is reapplied until the arguments run out, so `printf '%s\n' a b c` prints three lines, while a format with no conversions is printed once no matter how many arguments follow. Missing arguments consume empty (`%s`, `%c`) or zero (`%d`), and a non-numeric `%d` argument prints `printf: X: invalid number` on stderr, substitutes 0, and exits 1 -- bash's behavior, not an abort. Escapes are interpreted in FORMAT only, never in an argument: an argument is data. Deliberately unsupported, each a named error rather than silently wrong output: float conversions (`%f` and friends), field widths and precision (`%5d`, `%-10s`), `%b`, `%x`, and a trailing `%` with nothing after it: the subset agents actually type, with enough rope to diverge from bash elsewhere. `%d` accepts decimal, `0x` hex and leading-zero octal, each optionally signed; a leading zero commits the operand to octal, so `08` is an invalid number rather than eight, as in bash. A leading `--` ends the (nonexistent) options and is dropped, so `printf -- '%s\n' x` prints `x`. Output goes to `ctx.stdout`, so redirects and pipes compose (`printf 'line\n' > f` writes exactly `line\n`, `printf x | cat` works) and no trailing newline is ever added. One divergence follows from how termish already treats a failing command: `printf '%d\n' abc > f` aborts before the redirect is applied, so the substituted `0` lands in the transcript rather than in `f`, where bash would write it. The gap was expensive: agents write `printf '...\n' > f` as a matter of course, and scripts that passed on a real-bash rung died here with `printf: command not found`, so cross-rung conformance corpora had to avoid `printf` entirely (issue #18).
- **`termish.fs.check_filesystem`** -- a conformance kit for the `FileSystem` protocol, shipped in the package rather than in the test suite so that a backend author needs neither pytest nor a checkout of termish's tests: `from termish.fs import check_filesystem` and call it on an empty filesystem. It exercises all sixteen protocol methods, including the ranged read, append mode on `write`, and the `FileInfo.path` convention, raises `AssertionError` naming the method that misbehaved and what was expected, works relative to whatever `getcwd()` reports (so a filesystem rooted somewhere other than `/` is checked where it stands), and removes the scratch directory it created. The ranged read is the reason it exists: a backend that accepts `offset`/`size` and discards them passes every whole-file test there is.

### Changed
- **Pipes and redirects carry bytes.** `cat bin.dat > copy.dat` on a 256-byte file holding every byte value used to write a 512-byte copy, silently: the payload between stages was `str`, so every byte that was not valid UTF-8 became the three-byte encoding of U+FFFD on its way through. It now writes 256 bytes. What a pipe hands the next stage, what `>` and `>>` write, what `< file` feeds in, and what a heredoc body becomes (encoded UTF-8) are all bytes. Decoding happens at boundaries and only once: a text builtin decodes its own stdin with `errors="replace"`, exactly as it already did for file content, and the transcript `execute()` returns is decoded from the accumulated bytes at the end -- it is a display artifact, so undecodable output shows U+FFFD there while the bytes that reached a file or a pipe are untouched. No builtin decodes and re-encodes content it is only moving: `cat`, `head`, `tail`, `tee`, `zcat`/`gzcat`, `gzip -c` and `gzip -dc` write bytes; `head`/`tail` split lines at `\n` at the byte level; `cp` and `mv` already worked on bytes. `wc -c` counts bytes (`printf 'é\n' | wc -c` is 3), and `wc -m` now counts characters (2) instead of being an alias for `-c`.
- **`zcat` / `gzip -d` read stdin** when given no file operands, so `cat file.gz | zcat` and `cat f.gz | gunzip -c` work and archive builtins compose in a pipeline; with no operands and nothing piped in, the usage error is unchanged. `gzip -c`'s compressed output is real gzip bytes rather than a latin-1 transliteration of them.
- **The handler contract is unchanged, and `.buffer` is the new binary path.** `ctx.stdin` and `ctx.stdout` are still text streams -- now `io.TextIOWrapper`s over the byte buffer, UTF-8 with `errors="replace"` (a text read of binary never raises), no newline translation (`\r\n` survives), and writes passed straight through -- so a handler that writes `ctx.stdout.write("...")` or reads `ctx.stdin.read()` needs no change. A handler that wants bytes uses `ctx.stdout.buffer.write(data)` / `ctx.stdin.buffer.read()`, which nothing could do before: an injected command producing binary had no way to emit it. Flush before switching between the two views of one stream. `CommandResult.stderr` stays a `str`: `2>file` writes it encoded UTF-8, `2>&1` merges it into the byte stream after whatever the handler wrote, and transcript diagnostics are unchanged. This is a 0.2.0-class change in behaviour -- a caller that was reading the corrupted-but-predictable output of a binary pipeline sees different bytes -- even though no handler has to be rewritten.
- **Control-flow keywords now raise `ParseError`** instead of being resolved as commands. `for f in a b; do echo $f; done` used to produce three unrelated failures -- a transcript of `for: command not found` and `do: command not found`, then a `TerminalError` for `done` with exit 127 -- none of which said that loops are unimplemented. The parser now stops at the first such word and raises one diagnostic naming it: `for: control flow is not supported; use xargs or find -exec for iteration` for `for` / `while` / `until` / `do` / `done`, `if: control flow is not supported; use && and || for conditionals` for `if` / `then` / `elif` / `else` / `fi`, and a bare `case: control flow is not supported` for `case` / `esac`. Function definitions are rejected the same way -- `function: ...` for the `function` keyword and `greet(): ...` for the `greet() { ... }` form -- each suggesting that reusable commands be injected through `execute()`'s `commands` argument. The rule is command position only, the same place the command name is resolved: `echo for`, `grep -r done .`, `ls if`, `echo hi > for` and a file literally named `for` all keep working, and a quoted keyword is an ordinary word (`'for'` resolves as a command name, as in bash). Heredoc bodies, extracted before tokenization, are unaffected. This is `ParseError` rather than `TerminalError` for the reason command substitution already is: the shell cannot run the script at all, so there is no exit code or partial transcript to report.
- **`FileSystem.read` takes a byte range** -- `read(path, offset: int = 0, size: int = -1) -> bytes`. Whole-file was the protocol's only shape, so a caller that wanted a parquet footer or the tail of a log pulled the entire file across whatever sits behind the backend: memory, an RPC bridge, an HTTP request. The semantics are file-object semantics. `offset` counts bytes from the start and must be >= 0 (a negative offset raises `ValueError`); `size` of -1 reads to the end and 0 reads nothing; a read starting at or past the end returns `b""`; a read that runs past the end is truncated to what is there rather than raising. With both defaults the result is the old whole-file read byte for byte, so every existing caller -- including every builtin, none of which was rewritten to use ranges -- is unaffected. `MemoryFS` implements the range by slicing.
- **Implementers must accept the two new arguments.** Passing them to a filesystem written against the old `read(path)` raises `TypeError`, which is what makes this a 0.2.0-class change even though no *caller* has to change. Accepting them and ignoring them is worse than not implementing the range at all: the backend returns the whole file where the caller asked for a slice, and a caller that trusts the length or the starting position reads the wrong bytes. `check_filesystem` catches both.

### Fixed
- **`find -exec` now dispatches argv directly** instead of rebuilding and reparsing a shell command. Paths containing shell metacharacters such as `;`, `|`, `>`, or `&` are passed to both the per-item (`\;`) and batch (`+`) forms as ordinary command arguments, so filenames cannot inject extra commands or redirects.

## [0.1.9] - 2026-07-22

### Fixed
- **A failing command's own stdout now surfaces** instead of vanishing. A command writes into a private buffer that is normally drained at the end of the pipeline step; raising on a nonzero `CommandResult` jumped past that drain, so anything written *before* the failure was lost — even to `-i` / `2>&1` / a following pipe. The load-bearing case is an HTTP-client builtin (nontainer's `curl`) that writes a JSON error **body** and then exits 22 on the status: the body carries the actual explanation (`endpoints are module names WITHOUT .py: try /api/ev`), and it was invisible, leaving only `HTTP 404`. The output is now flushed to the transcript on the aborting raise, carried on `TerminalError.partial_output` as before. Exit codes and `&&`/`||` short-circuiting are unchanged. Edge: a failing command with a `> file` redirect aborts before the redirect is applied (redirects are processed post-return), so its body surfaces in the transcript rather than the file — previously lost to both.

## [0.1.8] - 2026-07-11

### Added
- **Stderr redirects are honored** instead of parsed-and-discarded. `2>file` captures the command's stderr (creating/truncating the file even when no stderr is produced, as in bash), `2>>file` appends, `2>/dev/null` suppresses, and `2>&1` merges stderr into stdout so it flows through pipes -- the `cmd 2>&1 | head -30` idiom now delivers the error text downstream. A failure whose stderr went to a file still aborts the pipeline (silently -- the diagnostic was consumed); a `2>&1` failure keeps the pipeline going and the last stage decides the exit code (bash without pipefail: `cat /missing 2>&1 | wc -l; echo $?` prints ` 1` then `0`). Redirect targets undergo variable expansion. The parser now emits `Redirect` nodes with types `2>`, `2>>`, `2>&1`; other fd merges (`>&1`, `1>&2`, `2>&2`) remain vacuous no-ops.
- **Stderr visibility.** The returned transcript now behaves like a terminal screen: when execution continues past a failure (`cmd; next`, `cmd && ...; next`, `cmd || rescue`), the failure's diagnostic is written into the transcript at that point. A failure with nothing executed after it still raises `TerminalError` (message unchanged, no duplication). Silent failures stay silent (`false`, or a `CommandResult` with empty stderr). A successful command's non-empty `CommandResult.stderr` (warnings) also surfaces in the transcript — never into the pipe, so `warncmd | wc -l` counts only stdout. `TerminalError` gains a `stderr` attribute carrying the failing handler's own stderr verbatim (`None` = the message is the diagnostic, `""` = silent). Previously an intermediate failure in a `;` sequence vanished entirely — a well-behaved plugin returning exit 2 + stderr produced a transcript indistinguishable from a hang.
- **xargs exit-code fidelity**: a failing sub-command's exit code and stderr now propagate through xargs's `TerminalError` (previously hardcoded to 1 with no stderr).
- **Variable expansion.** `$?` expands to the previous pipeline's exit code; `$VAR` / `${VAR}` read from an optional env dict (`execute(..., env=...)`). Expansion is execution-time and quote-aware: unquoted and double-quoted contexts expand, single quotes stay literal, `\$` escapes. Unset variables expand to empty and an unquoted arg that expands to nothing is removed (bash word removal). Expansion also applies to command names and redirect targets, and expanded values still glob (`echo $PAT` with `PAT=*.txt`). Unrecognized `$` forms (`$1`, `$$`, trailing `grep foo$` anchors) stay literal. The env dict is shared with handlers via `ctx.env` -- mutations are visible to later commands and persist across `execute()` calls when the caller reuses the dict. Closes the `cmd; echo exit=$?` gap where agents saw a literal `$?` and concluded the command hung.
- **`zcat`** / **`gzcat`** builtins -- decompress gzip files to stdout (equivalent to `gzip -dc`). Unlike `gzip -d`, no `.gz` suffix is required. Both names map to the same handler (Linux agents type `zcat`, macOS-trained ones `gzcat`). File arguments only -- piping compressed bytes via stdin is not supported (pipelines are text-based).

### Fixed
- **Command words expand as one list** (PR #15 review): an empty-expanding command name shifts away (`$UNSET echo hi` runs `echo hi`; `$UNSET` alone is a silent no-op), matching zsh. Expansions are deliberately never field-split -- zsh semantics, not bash: `CMD="echo hello"; $CMD` is a visible `command not found`, and an env value with spaces stays a single argument.
- **`\\` in double quotes** (PR #15 review): the double-quote backslash rule is now complete -- `"\\$NAME"` yields a literal backslash followed by the expansion, `"a\\b"` collapses to `a\b`, and backslashes before anything other than `\` or `$` stay untouched (`"a\.b"` regex escapes survive).

### Changed
- **Transcripts that continue past a failure now include the failure's diagnostic.** `cat /missing || true` used to return `""`; it now returns `cat: /missing: No such file or directory\n`. Callers asserting exact transcripts around rescued/ignored failures will see the new lines.
- **Command substitution `$(...)` now raises `ParseError`** ("not supported; run the inner command separately") in unquoted and double-quoted contexts instead of tokenizing into mangled args (`$`, `(`, `cmd`, `)`). Single-quoted `'$(...)'` remains a literal, as in bash.
- **Quoted command names and redirect targets are now unquoted before resolution** (`"ls" -la` works; `echo hi > "my file.txt"` writes to `my file.txt`, not a file with quotes in its name).
- **Tokenizer**: `$`, `?`, `{`, `}` are now word characters, so `$?`, `${NAME}`, and `file?.txt` stay single tokens instead of splitting.

## [0.1.7] - 2026-07-05

### Added
- **Here-documents.** `cmd <<EOF ... EOF` (and `<<'EOF'` / `<<"EOF"` — identical semantics since termish has no expansion) feed an inline body to the command's stdin. Bodies are extracted from the raw text before tokenization, so quotes, pipes, and redirects inside a body are inert. The delimiter line matches exactly or whitespace-stripped (agents indent). Multiple heredocs per line consume bodies in order; unterminated heredocs and missing delimiters raise `ParseError`. Composes with pipelines (`cat <<EOF | sort`) and `tee` for the write-a-multiline-file idiom that previously required quoting gymnastics.
- **Exit-code fidelity.** `TerminalError` gains an `exit_code` attribute (default 1, backward compatible): command-not-found raises 127, a failing `CommandResult` propagates its own code (a custom command's exit 22 now survives to the caller), and multi-pipeline scripts preserve the last failure's code alongside `partial_output`.
- **`file`** builtin -- minimal magic-byte sniffer covering gzip, zip, tar, PDF, PNG, JPEG, ELF, HTML, with a UTF-8/ASCII/binary fallback. Closes the "did my download actually produce a gzip?" sanity-check gap. Not a libmagic re-implementation -- no `--mime` / `-b` flags.
- **`true`** and **`false`** builtins -- POSIX no-ops that unblock the `cmd || true` swallow-failure idiom. Previously `cat /missing || true` failed with `true: command not found`.

### Fixed
- **Parser**: `2>&1` (and `>&1`) is now recognized as a no-op, matching the existing `2>file` behavior. Termish has no separate stderr stream during execution — handlers emit stderr only as a post-execution string on `CommandResult` — so any fd merge is vacuously a no-op. Previously the `>&` token fell through to "regular word" and `2 >& 1` became three positional args, breaking common idioms like `cmd 2>&1 | tail -20`.

## [0.1.6] - 2026-04-29

### Fixed
- **tar**: `-C dir` is now honored during archive creation (`-c`). Previously the flag was parsed but silently dropped, so `tar -czf out.tar.gz -C /tmp name` looked up `name` in the cwd instead of `/tmp` and failed with `tar: error creating archive: tar: name: No such file or directory`. File paths are now resolved under the `-C` dir while archive names stay as written; absolute file paths still win.

## [0.1.5] - 2026-04-18

### Added
- **Pluggable command injection** -- `execute()` and `execute_script()` accept an optional `commands` parameter: a mapping of name → handler that injects custom commands alongside builtins. Injected commands override builtins when names collide. Handlers receive a `CommandContext` and optionally return a `CommandResult` for exit code / stderr signaling.
- **`CommandContext`** and **`CommandResult`** types (`termish/context.py`) -- unified input/output for all command handlers. Both builtin and injected commands use the same signature.
- **`CommandFunc`** type alias updated to `Callable[[CommandContext], CommandResult | None]`.
- New exports: `CommandContext`, `CommandResult`, `CommandFunc`.

### Changed
- **All 30 builtin commands refactored** to use `CommandContext` signature internally (from `(args, stdin, stdout, fs)`). The public API (`execute()`, `execute_script()`) is unchanged — existing callers work without modification.
- **`xargs`** now resolves injected commands via `_resolve_command()` (not just builtins). Propagates `ctx.env` to sub-commands and wraps generic exceptions.
- **`gunzip`** uses `dataclasses.replace(ctx, ...)` for forward-compatible context propagation.
- Nested `execute()` / `execute_script()` calls inherit the parent's injected commands when `commands=None`.

### Fixed
- **Parser**: `:`, `@`, `,`, `%`, `+`, `!`, `^` added to `shlex.wordchars` so tokens like `user@host`, `100%`, `foo:bar` are not incorrectly split.

## [0.1.4] - 2026-04-06

### Fixed
- **grep**: BRE-style `\|` alternation now works — converts `\|` to ERE `|` before compilation since Python's `re` module uses ERE-like syntax. Both `grep "a\|b"` and `grep -E "a|b"` now produce the same result. `-F` (fixed strings) is unaffected.

## [0.1.3] - 2026-03-12

### Added
- **find**: `-exec {} +` batch form — accumulates matching paths and runs a single command at the end

### Fixed
- **find**: use `list_detailed()` instead of `list()` + per-file `stat()`, restoring timestamp metadata and eliminating N+1 calls
- **grep/find**: portable path handling — use `list()` relative paths with user-provided prefix to produce consistent output across FS implementations
- **grep -r / find**: preserve user-provided relative paths in output instead of normalizing to absolute
- **find -exec**: fix space-in-argument quoting for commands with quoted multi-word args
- **2>/dev/null**: treat stderr redirection as a no-op instead of erroring

## [0.1.2] - 2026-03-03

### Added
- **find**: compound predicates (`-a`, `-o`, `!`, parentheses), `-size` with units, `-exec`, `-iname`, `-print`, `-path`, `-delete`, `-empty`
- **grep**: `-e` (multiple patterns), `-m`/`--max-count`, `--exclude-dir`, `-q`/`--quiet`, `-L`/`--files-without-match`, `-H`/`--with-filename`, `-h`/`--no-filename`
- **sed**: `a` (append), `i` (insert), `c` (change), `q` (quit), `y///` (transliterate), `-E`/`-r` extended regex flag
- **diff**: `-r` (recursive directory comparison), `-U N` (configurable context lines), `-b` (ignore whitespace changes)
- **ls**: `-S` (sort by size), `-r` (reverse), `-1` (one per line), `-d` (list directory itself), `-F` (classify entries)
- **head/tail**: `-c` flag for byte count mode
- **gzip**: `-c` (write to stdout), `-1` through `-9` (compression level)
- **tar**: `--strip-components` for extraction, traditional no-dash flag form (e.g. `tar czf`)
- **cut**: `--output-delimiter`, `\t`/`\n` escape sequences in delimiter
- **wc**: `-L`/`--max-line-length`
- **touch**: `-c` (skip creating nonexistent files)
- **cp**: `-a` (archive mode, alias for `-r`)
- **mv**: `-f` (force) and `-n` (no-clobber) flags
- **jq**: `-S`/`--sort-keys`

### Fixed
- **gzip -c**: compress mode now correctly writes to stdout instead of creating a `.gz` file

### Changed
- **find -exec**: removed circular dependency by passing executor callable instead of importing `core.execute_script` inside predicate class
- Moved `grep` and `find` tests into dedicated test files

## [0.1.1] - 2026-02-28

### Fixed
- **jq last(expr)**: Uses sentinel instead of null check so null values aren't dropped
- **jq join()**: Skips null values instead of stringifying them
- **makedirs exist_ok**: Respects exist_ok=False flag
- **diff -i/-B/-w**: Shows original lines in output instead of preprocessed ones
- **sed assert**: Replaced bare assert with proper TerminalError
- **Trailing pipes**: Parser rejects trailing pipes instead of silently ignoring them
- **diff -i duplicate lines**: Fixed incorrect original line mapping when multiple lines collapse to the same preprocessed value
- **resolve_path**: Normalize paths with posixpath.normpath to handle `..` components

### Changed
- **_resolve_path**: Deduplicated into shared resolve_path helper in commands/_util.py
