"""What ``help`` says of each builtin: a one-line summary for the list,
its usage for ``help NAME``, and for a command that is a subset of the
GNU one, notes on what it reads and what it doesn't. The same text as
termish-ts's ``help-text.ts``, entry for entry (``jq`` is termish-py's
alone).
"""

from typing import NamedTuple


class HelpEntry(NamedTuple):
    summary: str
    usage: str
    notes: str = ""


_SED_NOTES = "\n".join(
    [
        "Supported (a subset of GNU sed):",
        "  -n          print only what p (or s///p) prints",
        "  -i          edit FILEs in place (no backup suffix)",
        r"  -E, -r      extended regex; without it, basic (\( \) \{ \} \| \+ \?)",
        "  addresses   N, $, /RE/, or a range A,B of those",
        "  commands    s/RE/REPL/[gip] (any delimiter), y/SRC/DST/, p, d, q,",
        "              a TEXT, i TEXT, c TEXT; separate them with ; or newlines",
        r"  REPL        & or \0 (the match), \1-\9 (groups), \n, \t",
        "Lines are edited one at a time: a pattern never matches across a newline.",
        "For more than this, use awk, or edit the file another way.",
        "Not supported: {...} blocks, ! (negation), first~step, A,+N, 0,/RE/,",
        "  hold space (h H g G x), n N P D, branches (b t T :label), = l r w,",
        "  s flags other than g i p (N, w, I, m, e), -i SUFFIX, -s, -z",
    ]
)


HELP: dict[str, HelpEntry] = {
    "[": HelpEntry(
        "evaluate a condition (same as test)",
        "[ EXPRESSION ]",
    ),
    "awk": HelpEntry(
        "scan and process text by patterns and fields",
        "awk [-F FS] [-v VAR=VALUE]... ('PROGRAM' | -f PROGFILE) [FILE...]",
    ),
    "basename": HelpEntry(
        "strip the directory from a path",
        "basename PATH [SUFFIX]",
    ),
    "cat": HelpEntry(
        "print files",
        "cat [-n] [-A | -e | -T] [FILE...]",
    ),
    "cd": HelpEntry(
        "change the working directory",
        "cd [DIR]",
    ),
    "comm": HelpEntry(
        "compare two sorted files line by line",
        "comm [-1] [-2] [-3] FILE1 FILE2",
    ),
    "command": HelpEntry(
        "run a command, or say whether one exists",
        "command -v NAME... | command -V NAME... | command NAME [ARG...]",
    ),
    "cp": HelpEntry(
        "copy files and directories",
        "cp [-r] [-a] SOURCE... DEST",
    ),
    "cut": HelpEntry(
        "select fields or characters from each line",
        "cut (-f LIST [-d DELIM] | -c LIST | -b LIST) [--complement] [FILE...]",
    ),
    "date": HelpEntry(
        "print the current or specified date and time",
        "date [-u] [-d STRING | --date=STRING] [+FORMAT | -I[date|hours|minutes|seconds] | -R]",
    ),
    "diff": HelpEntry(
        "compare files line by line",
        "diff [-u | -U N | -c | -q] [-r] [-i] [-w] [-b] [-B] FILE1 FILE2",
    ),
    "dirname": HelpEntry(
        "strip the last component from a path",
        "dirname PATH",
    ),
    "du": HelpEntry(
        "sum file sizes under directories (file bytes, not disk blocks)",
        "du [-s | -a] [-c] [-h] [PATH...]",
    ),
    "echo": HelpEntry(
        "print arguments",
        "echo [-n] [-e] [ARG...]",
    ),
    "false": HelpEntry(
        "fail, doing nothing",
        "false",
    ),
    "file": HelpEntry(
        "guess a file's type from its contents",
        "file FILE...",
    ),
    "find": HelpEntry(
        "search a directory tree",
        "find [PATH...] [-maxdepth N] [-mindepth N] [-name P] [-iname P] [-path P] [-type f|d] [-size N] [-empty] [-prune] [-print] [-delete] [-exec CMD {} ;]",
    ),
    "grep": HelpEntry(
        "search for a pattern in lines",
        "grep [-i] [-n] [-r] [-l | -L | -c | -o | -q] [-v] [-w] [-E | -F] [-A N] [-B N] [-C N] [-m N] [-e PATTERN]... PATTERN [FILE...]",
        "Repeat --include GLOB to accept any matching filename. Any --exclude GLOB or --exclude-dir GLOB match wins.",
    ),
    "gunzip": HelpEntry(
        "decompress .gz files",
        "gunzip [-k] [-f] [-c] FILE...",
    ),
    "gzcat": HelpEntry(
        "print .gz files decompressed (same as zcat)",
        "gzcat FILE...",
    ),
    "gzip": HelpEntry(
        "compress files",
        "gzip [-d] [-k] [-f] [-c] FILE...",
    ),
    "head": HelpEntry(
        "print the first lines of files",
        "head [-n N | -c N] [FILE...]",
    ),
    "help": HelpEntry(
        "list the commands, or show how one is used",
        "help [NAME]",
    ),
    "jq": HelpEntry(
        "query and transform JSON",
        "jq [-r] [-c] [-e] [-s] [-n] [-j] [-S] FILTER [FILE...]",
    ),
    "ls": HelpEntry(
        "list directory contents",
        "ls [-l] [-a] [-R] [-h] [-t | -S] [-r] [-d] [-F] [-1] [PATH...]",
    ),
    "md5sum": HelpEntry(
        "print or check MD5 checksums",
        "md5sum [-c] [FILE...]",
    ),
    "mkdir": HelpEntry(
        "make directories",
        "mkdir [-p] DIR...",
    ),
    "rmdir": HelpEntry(
        "remove empty directories",
        "rmdir [-p] [--ignore-fail-on-non-empty] DIR...",
    ),
    "mv": HelpEntry(
        "move or rename files",
        "mv [-f | -n] SOURCE... DEST",
    ),
    "paste": HelpEntry(
        "join lines of files side by side",
        "paste [-s] [-d LIST] [FILE...]",
    ),
    "printf": HelpEntry(
        "print formatted text",
        "printf FORMAT [ARG...]",
    ),
    "pwd": HelpEntry(
        "print the working directory",
        "pwd",
    ),
    "realpath": HelpEntry(
        "print absolute, normalized paths (symlinks not expanded)",
        "realpath [-e | -m] [-s] PATH...",
    ),
    "rev": HelpEntry(
        "reverse each line's characters",
        "rev [FILE...]",
    ),
    "rm": HelpEntry(
        "remove files and directories",
        "rm [-r] [-f] PATH...",
    ),
    "sed": HelpEntry(
        "edit text as a stream",
        "sed [-n] [-i] [-E] (-e SCRIPT)... | SCRIPT [FILE...]",
        _SED_NOTES,
    ),
    "seq": HelpEntry(
        "print a sequence of numbers",
        "seq [-s SEP] [-w] [FIRST [INCR]] LAST",
    ),
    "sha256sum": HelpEntry(
        "print or check SHA-256 checksums",
        "sha256sum [-c] [FILE...]",
    ),
    "sort": HelpEntry(
        "sort lines",
        "sort [-r] [-n] [-u] [-f] [-k FIELD]... [-t SEP] [FILE...]",
    ),
    "stat": HelpEntry(
        "show a file's size, type and times",
        "stat [-c FORMAT] PATH...  (FORMAT: %n %s %F %y %Y %w %W %%)",
    ),
    "tail": HelpEntry(
        "print the last lines of files",
        "tail [-n N | -n +N | -c N] [FILE...]",
    ),
    "tar": HelpEntry(
        "create, list or extract tar archives",
        "tar (-c | -x | -t) [-z] [-v] -f ARCHIVE [-C DIR] [--strip-components N] [PATH...]",
    ),
    "tee": HelpEntry(
        "copy stdin to stdout and files",
        "tee [-a] FILE...",
    ),
    "test": HelpEntry(
        "evaluate a condition",
        "test EXPRESSION",
    ),
    "touch": HelpEntry(
        "create files, or update their times",
        "touch [-c] FILE...",
    ),
    "tr": HelpEntry(
        "translate, squeeze or delete characters",
        "tr [-c] [-d] [-s] SET1 [SET2]",
    ),
    "true": HelpEntry(
        "succeed, doing nothing",
        "true",
    ),
    "uniq": HelpEntry(
        "collapse repeated adjacent lines",
        "uniq [-c] [-d | -u] [-i] [FILE]",
    ),
    "unzip": HelpEntry(
        "list or extract zip archives",
        "unzip [-l] [-o] [-d DIR] ARCHIVE",
    ),
    "wc": HelpEntry(
        "count lines, words and bytes",
        "wc [-l] [-w] [-c] [-m] [-L] [FILE...]",
    ),
    "which": HelpEntry(
        "say whether commands exist",
        "which NAME...",
    ),
    "type": HelpEntry(
        "say what each command is",
        "type NAME...",
    ),
    "xargs": HelpEntry(
        "run a command with arguments read from stdin",
        "xargs [-0] [-n N | -I REPLACE] [-t] COMMAND [ARG...]",
    ),
    "zcat": HelpEntry(
        "print .gz files decompressed",
        "zcat [-f] FILE...",
    ),
    "zip": HelpEntry(
        "create zip archives",
        "zip [-r] ARCHIVE PATH...",
    ),
}
