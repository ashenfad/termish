"""
Diff command for the terminal interpreter.

Exits as GNU diff does: 0 when the inputs match, 1 when they differ, 2
for trouble. A difference is reported on stdout alone, so exit 1 is
silent, as grep's is when nothing matches.
"""

import difflib
import re
from typing import TextIO

from termish.context import CommandContext, CommandResult
from termish.errors import TerminalError
from termish.fs import FileSystem

from ._argparse import CommandArgParser
from ._fserr import error_text

_SAME, _DIFFERENT, _TROUBLE = 0, 1, 2

# What ``surrogateescape`` decodes a byte that isn't UTF-8 to.
_ESCAPED_BYTE = re.compile("[\udc80-\udcff]")


def _lines(data: bytes) -> list[str]:
    """A file's lines, as they are compared: each byte that isn't UTF-8 is
    kept apart from every other, where U+FFFD would make them all alike."""
    return data.decode("utf-8", errors="surrogateescape").splitlines(keepends=True)


def _shown(line: str) -> str:
    """A compared line as valid text, with U+FFFD for what isn't UTF-8."""
    if not _ESCAPED_BYTE.search(line):
        return line
    return line.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def _collect_files(fs: FileSystem, root: str) -> set[str]:
    """Collect all file paths under root as relative paths."""
    items = fs.list_detailed(root, recursive=True)
    root_stripped = root.rstrip("/") if root != "/" else ""
    result = set()
    for item in items:
        if not item.is_dir:
            relative = item.path[len(root_stripped) :].lstrip("/")
            result.add(relative)
    return result


def _diff_pair(
    path1: str,
    path2: str,
    parsed,
    fs: FileSystem,
    stdout: TextIO,
) -> int:
    """Diff two files, writing output to stdout; the exit status."""

    def read_file(path: str) -> bytes:
        try:
            return fs.read(path)
        except FileNotFoundError:
            raise TerminalError(f"diff: {path}: No such file or directory")
        except IsADirectoryError:
            raise TerminalError(f"diff: {path}: Is a directory")
        except Exception as e:
            raise TerminalError(f"diff: {path}: {error_text(e)}")

    file1_bytes = read_file(path1)
    file2_bytes = read_file(path2)
    if file1_bytes == file2_bytes:
        return _SAME

    file1_lines = _lines(file1_bytes)
    file2_lines = _lines(file2_bytes)

    def preprocess(lines: list[str]) -> list[str]:
        result = lines
        if parsed.ignore_blank_lines:
            result = [line for line in result if line.strip()]
        if parsed.ignore_all_space:
            result = [re.sub(r"[ \t\r\f\v]+", "", line) for line in result]
        elif parsed.ignore_space_change:
            result = [
                re.sub(r"[ \t]+", " ", line).rstrip() + "\n"
                if line.endswith("\n")
                else re.sub(r"[ \t]+", " ", line).rstrip()
                for line in result
            ]
        if parsed.ignore_case:
            result = [line.lower() for line in result]
        return result

    needs_preprocess = (
        parsed.ignore_blank_lines
        or parsed.ignore_all_space
        or parsed.ignore_space_change
        or parsed.ignore_case
    )
    if needs_preprocess:
        cmp1 = preprocess(file1_lines)
        cmp2 = preprocess(file2_lines)
    else:
        cmp1 = file1_lines
        cmp2 = file2_lines

    if cmp1 == cmp2:
        return _SAME

    if parsed.brief:
        stdout.write(f"Files {path1} and {path2} differ\n")
        return _DIFFERENT

    n = parsed.unified_context
    if parsed.context:
        diff_lines = list(
            difflib.context_diff(cmp1, cmp2, fromfile=path1, tofile=path2, n=n)
        )
    else:
        diff_lines = list(
            difflib.unified_diff(cmp1, cmp2, fromfile=path1, tofile=path2, n=n)
        )

    if cmp1 is not file1_lines and diff_lines:
        from collections import defaultdict

        cmp_map: dict[str, list[str]] = defaultdict(list)
        for prep, orig in zip(cmp1, file1_lines):
            cmp_map[prep].append(orig)
        for prep, orig in zip(cmp2, file2_lines):
            cmp_map[prep].append(orig)
        for i, line in enumerate(diff_lines):
            if line.startswith(("---", "+++", "@@", "***", "--- ", "+++ ")):
                continue
            prefix = ""
            content = line
            if line and line[0] in ("-", "+", "!", " "):
                prefix = line[0]
                content = line[1:]
            originals = cmp_map.get(content)
            original = originals.pop(0) if originals else content
            diff_lines[i] = prefix + original

    for line in diff_lines:
        stdout.write(_shown(line))
    return _DIFFERENT


def _diff_recursive(parsed, fs: FileSystem, stdout: TextIO) -> int:
    """Recursively diff two directories; the worst exit status of any file."""
    dir1 = parsed.file1.rstrip("/")
    dir2 = parsed.file2.rstrip("/")

    files1 = _collect_files(fs, dir1)
    files2 = _collect_files(fs, dir2)

    all_files = sorted(files1 | files2)
    status = _SAME

    for rel in all_files:
        path1 = f"{dir1}/{rel}"
        path2 = f"{dir2}/{rel}"

        if rel not in files1:
            stdout.write(f"Only in {dir2}: {rel}\n")
            status = max(status, _DIFFERENT)
        elif rel not in files2:
            stdout.write(f"Only in {dir1}: {rel}\n")
            status = max(status, _DIFFERENT)
        else:
            status = max(status, _diff_pair(path1, path2, parsed, fs, stdout))
    return status


def diff(ctx: CommandContext) -> CommandResult | None:
    """Compare files line by line."""
    try:
        status = _diff(ctx)
    except TerminalError as e:
        # Any failure is trouble: exit 1 would say the files differ.
        raise TerminalError(e.message, exit_code=_TROUBLE)
    except Exception as e:
        raise TerminalError(f"diff: {error_text(e)}", exit_code=_TROUBLE)
    return None if status == _SAME else CommandResult(exit_code=status, stderr="")


def _diff(ctx: CommandContext) -> int:
    """Run diff; its exit status."""
    args, stdout, fs = ctx.args, ctx.stdout, ctx.fs
    parser = CommandArgParser(prog="diff", add_help=False)
    parser.add_argument("-u", "--unified", action="store_true")
    parser.add_argument("-U", "--unified-context", type=int, default=3)
    parser.add_argument("-c", "--context", action="store_true")
    parser.add_argument("-q", "--brief", action="store_true")
    parser.add_argument("-B", "--ignore-blank-lines", action="store_true")
    parser.add_argument("-w", "--ignore-all-space", action="store_true")
    parser.add_argument("-b", "--ignore-space-change", action="store_true")
    parser.add_argument("-i", "--ignore-case", action="store_true")
    parser.add_argument("-r", "--recursive", action="store_true")
    parser.add_argument("file1", nargs="?")
    parser.add_argument("file2", nargs="?")

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"diff: unknown option: {unknown[0]}")

    if not parsed.file1 or not parsed.file2:
        raise TerminalError(
            "diff: requires two file arguments (e.g., diff file1.txt file2.txt)"
        )

    # Recursive directory diff
    if parsed.recursive and fs.isdir(parsed.file1) and fs.isdir(parsed.file2):
        return _diff_recursive(parsed, fs, stdout)

    return _diff_pair(parsed.file1, parsed.file2, parsed, fs, stdout)
