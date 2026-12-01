"""
I/O commands for the terminal interpreter.
"""

from termish.context import CommandContext, CommandResult
from termish.errors import TerminalError

from ._argparse import CommandArgParser
from ._fserr import error_text
from ._util import split_lines


def echo(ctx: CommandContext) -> CommandResult | None:
    """Echo arguments to stdout."""
    args, _stdin, stdout, _fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    # Manual flag parsing: echo treats unknown flags as literal text
    newline = True
    interpret_escapes = False
    text_start = 0
    for i, arg in enumerate(args):
        match arg:
            case "-n":
                newline = False
                text_start = i + 1
            case "-e":
                interpret_escapes = True
                text_start = i + 1
            case "-ne" | "-en":
                newline = False
                interpret_escapes = True
                text_start = i + 1
            case _:
                break

    text = " ".join(args[text_start:])

    if interpret_escapes:
        result: list[str] = []
        j = 0
        while j < len(text):
            if text[j] == "\\" and j + 1 < len(text):
                match text[j + 1]:
                    case "n":
                        result.append("\n")
                    case "t":
                        result.append("\t")
                    case "\\":
                        result.append("\\")
                    case "a":
                        result.append("\a")
                    case "b":
                        result.append("\b")
                    case other:
                        result.append("\\" + other)
                j += 2
            else:
                result.append(text[j])
                j += 1
        text = "".join(result)

    stdout.write(text + ("\n" if newline else ""))


# printf lives in .printf; re-exported here beside the other output commands.
from .printf import printf  # noqa: E402,F401


def cat(ctx: CommandContext) -> CommandResult | None:
    """Concatenate files and print on the standard output."""
    args, stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    parser = CommandArgParser(prog="cat", add_help=False)
    parser.add_argument(
        "-A", "--show-all", action="store_true", help="equivalent to -eT"
    )
    parser.add_argument("-e", action="store_true", help="display $ at end of each line")
    parser.add_argument(
        "-T", "--show-tabs", action="store_true", help="display TAB as ^I"
    )
    parser.add_argument(
        "-n", "--number", action="store_true", help="number all output lines"
    )
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"cat: unknown option: {unknown[0]}")

    show_ends = parsed.e or parsed.show_all
    show_tabs = parsed.show_tabs or parsed.show_all
    show_numbers = parsed.number

    def format_content(content: str) -> str:
        lines = content.splitlines(keepends=True)
        result = []
        for i, line in enumerate(lines):
            # Handle line ending
            has_newline = line.endswith("\n")
            line_content = line.rstrip("\n")

            # Show tabs as ^I
            if show_tabs:
                line_content = line_content.replace("\t", "^I")

            # Show end of line marker
            if show_ends:
                line_content = line_content + "$"

            # Add line number
            if show_numbers:
                line_content = f"{i + 1:6d}  {line_content}"

            # Restore newline if original had one
            if has_newline:
                line_content += "\n"

            result.append(line_content)

        # Handle case where content doesn't end with newline
        if content and not content.endswith("\n") and show_ends:
            # Already handled above
            pass

        return "".join(result)

    display = show_ends or show_tabs or show_numbers

    def emit(data: bytes) -> None:
        """Copy content out: bytes unchanged, unless a display flag asks
        for a rendering, which is a text view by definition."""
        if display:
            stdout.write(format_content(data.decode("utf-8", errors="replace")))
        else:
            stdout.flush()
            stdout.buffer.write(data)

    if not parsed.files:
        emit(stdin.buffer.read())
        return

    for path in parsed.files:
        if path == "-":
            emit(stdin.buffer.read())
            continue

        try:
            emit(fs.read(path))
        except FileNotFoundError:
            raise TerminalError(f"cat: {path}: No such file or directory")
        except IsADirectoryError:
            raise TerminalError(f"cat: {path}: Is a directory")
        except Exception as e:
            raise TerminalError(f"cat: {path}: {error_text(e)}")


def head(ctx: CommandContext) -> CommandResult | None:
    """Output the first part of files."""
    args, stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    # Pre-process: rewrite -N shorthand to -n N
    processed_args = list(args)
    if (
        processed_args
        and processed_args[0].startswith("-")
        and processed_args[0][1:].isdigit()
    ):
        processed_args = ["-n", processed_args[0][1:]] + processed_args[1:]

    parser = CommandArgParser(prog="head", add_help=False)
    parser.add_argument("-n", "--lines", type=int, default=10)
    parser.add_argument("-c", "--bytes", type=int, default=0)
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(processed_args)
    if unknown:
        raise TerminalError(f"head: unknown option: {unknown[0]}")

    byte_mode = parsed.bytes > 0
    limit = parsed.bytes if byte_mode else parsed.lines

    def emit(data: bytes) -> None:
        """Write the leading bytes or lines, whichever was asked for."""
        stdout.flush()
        if byte_mode:
            stdout.buffer.write(data[:limit])
        else:
            for line in split_lines(data)[:limit]:
                stdout.buffer.write(line)

    if not parsed.files:
        emit(stdin.buffer.read())
        return

    for i, path in enumerate(parsed.files):
        if len(parsed.files) > 1:
            stdout.write(f"==> {path} <==\n")

        try:
            emit(fs.read(path))
        except Exception as e:
            raise TerminalError(f"head: cannot open '{path}': {error_text(e)}")

        if i < len(parsed.files) - 1:
            stdout.write("\n")


def tail(ctx: CommandContext) -> CommandResult | None:
    """Output the last part of files."""
    args, stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    # Pre-process: rewrite -N shorthand to -n N
    processed_args = list(args)
    if (
        processed_args
        and processed_args[0].startswith("-")
        and processed_args[0][1:].isdigit()
    ):
        processed_args = ["-n", processed_args[0][1:]] + processed_args[1:]

    parser = CommandArgParser(prog="tail", add_help=False)
    parser.add_argument("-n", "--lines", type=str, default="10")
    parser.add_argument("-c", "--bytes", type=int, default=0)
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(processed_args)
    if unknown:
        raise TerminalError(f"tail: unknown option: {unknown[0]}")

    byte_mode = parsed.bytes > 0

    if byte_mode:
        byte_limit = parsed.bytes

        def emit_bytes(data: bytes) -> None:
            stdout.flush()
            stdout.buffer.write(data[-byte_limit:])

        if not parsed.files:
            emit_bytes(stdin.buffer.read())
            return

        for i, path in enumerate(parsed.files):
            if len(parsed.files) > 1:
                stdout.write(f"==> {path} <==\n")
            try:
                emit_bytes(fs.read(path))
            except Exception as e:
                raise TerminalError(f"tail: cannot open '{path}': {error_text(e)}")
            if i < len(parsed.files) - 1:
                stdout.write("\n")
        return

    # Parse limit: "+N" means from line N onwards, plain N means last N lines
    # Handle case where parser splits "+3" into "+" and "3"
    limit_str = parsed.lines
    if limit_str == "+" and parsed.files and parsed.files[0].isdigit():
        limit_str = "+" + parsed.files.pop(0)

    if not limit_str.lstrip("+").isdigit():
        raise TerminalError(f"tail: invalid number of lines: '{limit_str}'")
    from_start = False
    if limit_str.startswith("+"):
        from_start = True
        limit = int(limit_str[1:])
    else:
        limit = int(limit_str)

    def emit_lines(data: bytes) -> None:
        all_lines = split_lines(data)
        selected = all_lines[limit - 1 :] if from_start else all_lines[-limit:]
        stdout.flush()
        for line in selected:
            stdout.buffer.write(line)

    if not parsed.files:
        emit_lines(stdin.buffer.read())
        return

    for i, path in enumerate(parsed.files):
        if len(parsed.files) > 1:
            stdout.write(f"==> {path} <==\n")

        try:
            emit_lines(fs.read(path))
        except Exception as e:
            raise TerminalError(f"tail: cannot open '{path}': {error_text(e)}")

        if i < len(parsed.files) - 1:
            stdout.write("\n")


def tee(ctx: CommandContext) -> CommandResult | None:
    """Read from stdin and write to stdout and files."""
    args, stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    parser = CommandArgParser(prog="tee", add_help=False)
    parser.add_argument("-a", "--append", action="store_true")
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"tee: unknown option: {unknown[0]}")

    content = stdin.buffer.read()

    # Write to stdout
    stdout.flush()
    stdout.buffer.write(content)

    # Write to each file
    mode = "a" if parsed.append else "w"
    for path in parsed.files:
        try:
            fs.write(path, content, mode=mode)
        except Exception as e:
            raise TerminalError(f"tee: {path}: {error_text(e)}")
