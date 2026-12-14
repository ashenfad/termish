"""Parse shell script text into the AST in ``termish.ast``.

Control flow other than if statements and simple for loops, functions and
arithmetic substitution are not implemented. They fail here, before
anything runs, each with a diagnostic that says where it is and what to
do instead (rather than as several "command not found" lines), and
every one in the script at once, so a single retry can fix them all.
Each stage keeps, for every character it outputs, the offset in the
text it read, so a token's place in the script is known.
"""

from __future__ import annotations

import re
import shlex
import uuid
from typing import Callable, NoReturn

from .ast import (
    Capture,
    Command,
    Conditional,
    ForLoop,
    Operator,
    Pipeline,
    Redirect,
    Script,
)
from .quote_masker import mask_quotes, unmask_quotes


class ParseError(Exception):
    """Raised when the parser encounters invalid syntax."""

    pass


_MERGES = (">&", "1>&", "2>&")
_REDIRECTS = (">", ">>", "<", "1>", "1>>", "2>", "2>>")
_NON_TARGETS = (*_REDIRECTS, *_MERGES, "<<", ";", "|", "\n", "&&", "||")

_HD_KEY = "__termish_heredoc_{n}__"

_FUNCTION_ADVICE = (
    "function definitions are not supported; "
    "inject reusable commands through execute()'s 'commands' argument"
)
_LOOP_ADVICE = "control flow is not supported; use xargs or find -exec for iteration"
_IF_KEYWORDS = ("then", "elif", "else", "fi")
_SUBSTITUTION_ADVICE = (
    "Command substitution '$(...)' requires a whole argument or assignment value"
)
_ARITHMETIC_ADVICE = (
    "arithmetic expansion $((...)) is not supported; compute it in code"
)
_ASSIGNMENT_ADVICE = (
    "variable assignment requires a standalone NAME=value other than PWD"
)
_BACKGROUND_ADVICE = (
    "'&' is not supported: commands run one at a time, in order "
    "(for both outputs in one file, use > FILE 2>&1)"
)
_CASE_END_ADVICE = (
    "';;' is not supported: it only ends a case branch, and case is not "
    "supported; separate commands with ';'"
)
_HERE_STRING_ADVICE = (
    "'<<<' (a here-string) is not supported; pipe the text in instead (echo WORD | CMD)"
)
_HEREDOC_DASH_ADVICE = (
    "'<<-' (a heredoc that strips tabs) is not supported; "
    "use '<<', whose closing delimiter may be indented"
)
_UNTERMINATED_QUOTE = "unterminated quote: nothing closes this one"

#: A word that assigns a variable, as bash reads one in command position
#: (``N=3``, ``X="a b"``).
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


class _Diagnostics:
    """What's wrong with a script, by where: offsets into the text given
    to ``to_script``, reported as lines and columns."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._found: list[tuple[int, str]] = []

    def add(self, offset: int, message: str) -> None:
        self._found.append((offset, message))

    def fail(self, offset: int, message: str) -> NoReturn:
        """Add a problem nothing can be parsed past, and raise them all."""
        self.add(offset, message)
        self.raise_if_any()
        raise ParseError(message)

    def raise_if_any(self) -> None:
        """Raise every problem found, in the order they come in the script."""
        if not self._found:
            return
        lines: list[str] = []
        for offset, message in sorted(self._found, key=lambda f: f[0]):
            line = f"{self._place(offset)}: {message}"
            if line not in lines:
                lines.append(line)
        raise ParseError("\n".join(lines))

    def _place(self, offset: int) -> str:
        """``line L, col C``, both from 1."""
        before = self._text[:offset]
        return f"line {before.count(chr(10)) + 1}, col {offset - before.rfind(chr(10))}"


def _substitutions(text: str) -> list[tuple[int, str]]:
    """Where each ``$(`` and ``$((`` in ``text`` starts, unless escaped."""
    out: list[tuple[int, str]] = []
    i = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text.startswith("$((", i):
            out.append((i, _ARITHMETIC_ADVICE))
            i += 3
            continue
        if text.startswith("$(", i):
            out.append((i, _SUBSTITUTION_ADVICE))
            i += 2
            continue
        i += 1
    return out


# A transform's output is traced: each character's offset in its input,
# and one past the end, for the end of the text.
_Traced = tuple[str, list[int]]


def _untraced(text: str) -> _Traced:
    return text, list(range(len(text) + 1))


def _trace_spans(text: str, spans: list[tuple[int, int, str]]) -> _Traced:
    """``text`` with each ``(start, end)`` span replaced by its string,
    traced: the replacement maps to its span's start."""
    out: list[str] = []
    origin: list[int] = []
    pos = 0
    for start, end, by in spans:
        out.append(text[pos:start])
        origin.extend(range(pos, start))
        out.append(by)
        origin.extend([start] * len(by))
        pos = end
    out.append(text[pos:])
    origin.extend(range(pos, len(text) + 1))
    return "".join(out), origin


_QUOTED = re.compile(r"__Q_[0-9a-f]+_\d+__")


def _trace_mask(before: str, masked: str, mask_map: dict[str, str]) -> list[int]:
    """Each character of ``masked``'s offset in ``before``, the text it
    masked: a placeholder maps to the start of the quoted span it stands
    for."""
    origin: list[int] = []
    i = j = 0
    while i < len(masked):
        m = _QUOTED.match(masked, i)
        if m is not None and m.group(0) in mask_map:
            origin.extend([j] * len(m.group(0)))
            i += len(m.group(0))
            j += len(mask_map[m.group(0)])
        else:
            origin.append(j)
            i += 1
            j += 1
    origin.append(len(before))
    return origin


#: What a word starts after: whitespace, a newline, or an operator
#: character. A ``#`` starts a comment only there, as in bash.
_WORD_BREAKS = frozenset(" \t\r\n;&|<>()")


def _comments(text: str) -> list[tuple[int, int]]:
    """The comments in ``text``, as ``(start, end)`` spans.

    A ``#`` starts a comment when it is unquoted, unescaped, and starts
    a word: at the beginning of a line, or after whitespace or an
    operator character (``echo hi;# note``). Inside a word it is a
    literal character (``a#b``, ``http://host/page#frag``, ``$#``). A
    comment runs to the end of its line, and quotes in it are inert
    (``# don't``). The heredoc scanner and the tokenizer both go by
    this, so neither sees a ``<<`` or ``$(`` in a comment.
    """
    spans: list[tuple[int, int]] = []
    in_single = in_double = False
    word_start = True
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and not in_single:
            i += 2
            word_start = False
            continue
        if c == "'" and not in_double:
            in_single = not in_single
        elif c == '"' and not in_single:
            in_double = not in_double
        elif c == "#" and word_start and not in_single and not in_double:
            end = text.find("\n", i)
            end = len(text) if end == -1 else end
            spans.append((i, end))
            i = end
            continue
        word_start = c in _WORD_BREAKS and not in_single and not in_double
        i += 1
    return spans


def _drop_comments(text: str) -> str:
    """``text`` without its comments; the newlines that end them stay."""
    return _trace_drop_comments(text)[0]


def _trace_drop_comments(text: str) -> _Traced:
    """``text`` without its comments, traced."""
    if "#" not in text:
        return _untraced(text)
    return _trace_spans(text, [(start, end, "") for start, end in _comments(text)])


def _find_heredoc_ops(line: str) -> list[int]:
    """Positions of ``<<`` operators OUTSIDE quotes in a raw line.

    Expansion happens at execution time, never at parse time, so quote
    state is a simple two-flag scan; backslash escapes the next char
    outside single quotes. A comment is cut off first: the tokenizer
    drops it, and a ``<<`` in it must not start a phantom heredoc.
    Triple ``<<<`` (herestring) is not supported and is skipped so it
    falls through to the tokenizer as a normal parse problem.
    """
    line = _drop_comments(line)
    positions: list[int] = []
    in_single = in_double = False
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and not in_single:
            i += 2
            continue
        if c == "'" and not in_double:
            in_single = not in_single
        elif c == '"' and not in_single:
            in_double = not in_double
        elif (
            c == "<"
            and not in_single
            and not in_double
            and line[i + 1 : i + 2] == "<"
            and line[i + 2 : i + 3] != "<"
            and line[i - 1 : i] != "<"
        ):
            positions.append(i)
            i += 2
            continue
        i += 1
    return positions


def _extract_heredocs(
    text: str, found: _Diagnostics
) -> tuple[str, list[int], dict[str, tuple[str, str]]]:
    """Pull here-document bodies out of the raw text BEFORE tokenizing.

    ``cmd <<EOF`` / ``<<'EOF'`` / ``<<"EOF"`` — the operator span is
    replaced with ``<< __termish_heredoc_N__`` and the body (the lines
    following the command line, up to the delimiter line) is stored in
    the returned map as ``key -> (delimiter, body)``. Bodies are raw:
    never expanded, quotes and operators inert (bodies behave as if the
    delimiter were quoted, so quoted and unquoted delimiters are
    identical — unlike bash, which expands under unquoted delimiters).
    The delimiter line matches exactly or whitespace-stripped (agents
    indent). Multiple heredocs on one line consume bodies in order.

    Returns the text, traced, and the bodies. Reports a missing
    delimiter word or an unterminated heredoc.
    """
    if "<<" not in text:
        return (*_untraced(text), {})

    heredocs: dict[str, tuple[str, str]] = {}
    out_lines: list[str] = []
    out_origins: list[list[int]] = []
    lines = text.split("\n")
    line_starts: list[int] = []
    at = 0
    for raw in lines:
        line_starts.append(at)
        at += len(raw) + 1

    def span(k: int, start: int = 0) -> list[int]:
        return list(range(line_starts[k] + start, line_starts[k] + len(lines[k])))

    counter = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        origin = span(i)
        # Join line continuations of the COMMAND line here (bodies below
        # are consumed raw — a trailing backslash inside a body must
        # survive, which is why the global continuation pass can't run
        # before extraction). Odd trailing backslashes = continuation.
        while (len(line) - len(line.rstrip("\\"))) % 2 == 1 and i + 1 < len(lines):
            i += 1
            indent = len(lines[i]) - len(lines[i].lstrip(" \t"))
            line = line[:-1] + " " + lines[i][indent:]
            origin = origin + span(i, indent)
        # where the command line's newline is, for the output's
        line_end = line_starts[i] + len(lines[i])
        pending: list[tuple[str, str, int]] = []  # delimiters awaiting bodies
        ops = _find_heredoc_ops(line)
        # rewrite right-to-left so positions stay valid
        for pos in reversed(ops):
            here = origin[pos]
            if line[pos + 2 : pos + 3] == "-":
                found.fail(here, _HEREDOC_DASH_ADVICE)
            j = pos + 2
            while j < len(line) and line[j] in " \t":
                j += 1
            if j >= len(line):
                found.fail(here, "Expected delimiter after '<<'")
            quote = line[j] if line[j] in "'\"" else ""
            if quote:
                end = line.find(quote, j + 1)
                if end == -1:
                    found.fail(origin[j], "Unterminated quote in heredoc delimiter")
                delim = line[j + 1 : end]
                j = end + 1
            else:
                end = j
                while end < len(line) and line[end] not in " \t|;&<>":
                    end += 1
                delim = line[j:end]
                j = end
            if not delim:
                found.fail(here, "Expected delimiter after '<<'")
            key = _HD_KEY.format(n=counter)
            counter += 1
            line = f"{line[:pos]}<< {key}{line[j:]}"
            origin = origin[:pos] + [here] * (3 + len(key)) + origin[j:]
            pending.insert(0, (key, delim, here))  # reversed scan -> restore order
        out_lines.append(line)
        out_origins.append(origin + [line_end])
        i += 1
        for key, delim, here in pending:
            body_lines: list[str] = []
            while True:
                if i >= len(lines):
                    found.fail(
                        here,
                        f"Unterminated heredoc: expected '{delim}' before end of input",
                    )
                candidate = lines[i]
                i += 1
                if candidate == delim or candidate.strip() == delim:
                    break
                body_lines.append(candidate)
            body = "\n".join(body_lines) + "\n" if body_lines else ""
            heredocs[key] = (delim, body)
    # Each line's origin ends with its newline's offset. The last line's
    # newline isn't output: its entry stands for the end of the text.
    traced = [o for origin in out_origins for o in origin]
    traced[-1] = len(text)
    return "\n".join(out_lines), traced, heredocs


def _handle_line_continuation(text: str) -> _Traced:
    """Remove backslash-newline sequences (line continuation).

    In shell, a backslash followed by a newline joins lines together.
    We also strip leading whitespace from the continuation line to match
    common usage patterns like:

        git add \\
          file1.txt \\
          file2.txt
    """
    # Replace \<newline><optional whitespace> with a single space
    spans = [(m.start(), m.end(), " ") for m in re.finditer(r"\\\n[ \t]*", text)]
    return _trace_spans(text, spans)


#: Characters that mean something bare: operators, globs, quotes, a
#: comment's start, brace expansion.
_MEANINGFUL = frozenset("|;<>&*?[]'\"#{},")


def _keep_escapes(text: str, mask_map: dict[str, str]) -> str:
    r"""Protect the backslash of an unquoted ``\$`` or ``\\`` from shlex,
    and quote an escaped character that means something bare.

    shlex (posix) drops the backslash of every escape, but expansion
    runs after tokenizing and needs it to tell ``\$NAME`` (a literal
    ``$NAME``) from ``$NAME``, and ``\\$NAME`` (a backslash, then an
    expansion) from ``\$NAME``. Doubling those two escapes makes shlex
    hand the original pair through, and expansion resolves it, as it
    already does inside double quotes. An escaped character that means
    something bare (an operator, a glob, a quote, a comment's start,
    brace expansion) is masked as the quoted form of itself (added to
    ``mask_map``), so it is a literal everywhere a quoted one is: ``\;``
    is a word, never the separator, and ``\*`` never globs. Every other
    escape is left for shlex to resolve. ``text`` is quote-masked, so
    every backslash in it is unquoted.
    """
    if "\\" not in text:
        return text
    session = uuid.uuid4().hex[:8]
    out: list[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in "$\\":
                # an escaped backslash, then the escape itself: shlex
                # reads the two back as the original backslash and nxt
                out.append("\\\\" + "\\" + nxt)
            elif nxt in _MEANINGFUL:
                key = "__E_" + session + "_" + str(len(mask_map)) + "__"
                mask_map[key] = '"\'"' if nxt == "'" else "'" + nxt + "'"
                out.append(key)
            else:
                out.append(c + nxt)
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _token_starts(text: str, lexer: shlex.shlex) -> list[int]:
    """Where each token ``lexer`` makes of ``text`` starts, by its rules:
    a word is a run of its word characters and escapes, a run of its
    punctuation characters is one token, and a newline or any other
    character is a token of its own."""
    starts: list[int] = []
    words, punctuation = lexer.wordchars, lexer.punctuation_chars
    i = 0
    while i < len(text):
        c = text[i]
        if c in " \t\r":
            i += 1
            continue
        starts.append(i)
        if c in punctuation:
            while i < len(text) and text[i] in punctuation:
                i += 1
        elif c in words or c == "\\":
            while i < len(text):
                if text[i] == "\\":
                    i += 2
                elif text[i] in words:
                    i += 1
                else:
                    break
        else:
            i += 1
    return starts


def _unclosed_quote(masked: str) -> int | None:
    """Where a quote opens that nothing closes, in quote-masked text
    (comments already dropped): any quote character left, not escaped."""
    i = 0
    while i < len(masked):
        c = masked[i]
        if c == "\\":
            i += 2
            continue
        if c in "'\"":
            return i
        i += 1
    return None


def _mask_captures(
    text: str, at: Callable[[int], int], found: _Diagnostics
) -> tuple[str, dict[int, Capture]]:
    """Hide complete capture words before quote masking. Preserve offsets
    so a token can consume only the pipeline parsed at its own position."""
    captures: dict[int, Capture] = {}
    masked = list(text)
    quote = ""
    start = i = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if not quote and c in " \t\r\n;&|<>":
            i += 1
            start = i
            continue
        if not quote and c == "#" and i == start:
            i = text.find("\n", i)
            if i < 0:
                break
            continue
        if c in "'\"":
            if not quote:
                quote = c
            elif quote == c:
                quote = ""
        if quote == "'" or not text.startswith("$(", i) or text.startswith("$((", i):
            i += 1
            continue
        begin = i - len(quote)
        if begin != start and not _ASSIGNMENT.fullmatch(text[start:begin]):
            # Keep embedded substitutions visible to the refusal pass.
            i += 2
            continue
        j = i + 2
        inner_quote = ""
        word_start = True
        while j < len(text):
            ch = text[j]
            if ch == "#" and word_start:
                # A comment hides every possible terminator on this line.
                found.fail(
                    at(i), "Command substitution has no closing ')' before comment"
                )
            if ch == "\\" and inner_quote != "'":
                word_start = False
                j += 2
                continue
            if ch in "'\"":
                if not inner_quote:
                    inner_quote = ch
                elif inner_quote == ch:
                    inner_quote = ""
            elif not inner_quote and ch == ")":
                break
            elif not inner_quote and (ch in "(;\n" or text.startswith(("&&", "||"), j)):
                found.fail(at(i), "Command substitution requires one simple pipeline")
            elif inner_quote != "'" and text.startswith("$(", j):
                found.fail(at(i), "Command substitution cannot nest")
            word_start = not inner_quote and ch in _WORD_BREAKS
            j += 1
        end = j + 1 + len(quote)
        if (
            j >= len(text)
            or (quote and text[j + 1 : j + 2] != quote)
            or (end < len(text) and text[end] not in " \t\r\n;&|<>")
        ):
            found.fail(at(i), _SUBSTITUTION_ADVICE)
        try:
            script = _to_script(text[i + 2 : j], allow_capture=False)
        except ParseError as error:
            found.fail(at(i), f"Command substitution: {error}")
        if len(script.pipelines) != 1 or not script.pipelines[0].commands:
            found.fail(at(i), "Command substitution requires one simple pipeline")
        captures[at(start)] = Capture(script.pipelines[0])
        masked[begin:end] = "_" * (end - begin)
        quote = ""
        i = end
    return "".join(masked), captures


def to_script(text: str) -> Script:
    """
    Parse a command string into a Script AST node.

    Args:
        text: The shell command string.

    Returns:
        A Script node containing the parsed pipelines.

    Raises:
        ParseError: If the syntax is invalid, or the script uses what
            termish doesn't support; the message says where each is.
    """
    return _to_script(text, allow_capture=True)


def _to_script(text: str, *, allow_capture: bool) -> Script:
    if not text or not text.strip():
        return Script(pipelines=[])
    found = _Diagnostics(text)

    # 0a. Extract heredoc bodies (raw text — before continuation and
    # masking so bodies are preserved byte-for-byte)
    extracted, extracted_origin, heredocs = _extract_heredocs(text, found)

    # 0b. Handle line continuation (backslash-newline)
    joined, joined_origin = _handle_line_continuation(extracted)

    captures = {}
    if allow_capture and "$(" in joined:
        joined, captures = _mask_captures(
            joined, lambda i: extracted_origin[joined_origin[i]], found
        )

    # 0c. Drop comments here rather than in shlex, whose commenters
    # start one at any '#', even mid-word, and before masking, which
    # would pair the apostrophe in "# don't" with a quote on a later line.
    uncommented, uncommented_origin = _trace_drop_comments(joined)

    # 1. Mask quoted strings to prevent shlex from stripping quotes
    # This preserves "'*'" as "'*'" in the token stream instead of "*"
    masked_text, mask_map = mask_quotes(uncommented)
    mask_origin = _trace_mask(uncommented, masked_text, mask_map)

    def to_input(i: int) -> int:
        return extracted_origin[joined_origin[uncommented_origin[mask_origin[i]]]]

    # Remaining substitutions are unsupported; report them
    # rather than let "$(cmd)" tokenize into mangled args ("$", "(",
    # "cmd", ")") or pass through unexpanded inside double quotes.
    # Checked once comments are gone, so one may mention it.
    # Single-quoted "$(...)" and an escaped "\$(" stay harmless literals,
    # exactly as in bash.
    for index, message in _substitutions(masked_text):
        found.add(to_input(index), message)
    for key in _QUOTED.finditer(masked_text):
        original = mask_map.get(key.group(0), "")
        if original[:1] == '"':
            at = to_input(key.start())
            for index, message in _substitutions(original):
                found.add(at + index, message)

    # Every closed quote is now a placeholder, so a quote character left
    # (and not escaped) opens one that nothing closes.
    open_quote = _unclosed_quote(masked_text)
    if open_quote is not None:
        found.fail(to_input(open_quote), _UNTERMINATED_QUOTE)

    # Configure shlex to handle shell punctuation as separate tokens
    # punctuation_chars=True ensures "ls|grep" becomes ["ls", "|", "grep"]
    lexer = shlex.shlex(
        _keep_escapes(masked_text, mask_map), posix=True, punctuation_chars=True
    )

    # shlex with punctuation_chars=True has a narrow wordchars set that
    # excludes several characters which are NOT shell operators and should
    # be treated as part of words.  Without this, "user@host" splits into
    # ["user", "@", "host"], "100%" into ["100", "%"], etc.
    # "$?{}" keeps variable forms ("$?", "$NAME", "${NAME}") intact as
    # single words for execution-time expansion. "[]" keeps a glob's
    # class ("a/[bc]*") one word; `[ -f x ]` still splits on its spaces.
    lexer.wordchars += ":@,%+!^$?{}[]#"
    # Comments are already gone; a '#' left is part of a word.
    lexer.commenters = ""

    # Treat newlines as tokens, not whitespace, so we can use them as separators
    lexer.whitespace = " \t\r"

    try:
        tokens = list(lexer)
    except ValueError as e:
        raise ParseError(f"Tokenization error: {e}") from e

    # Where each token is: by the lexer's rules, over the masked text. If
    # the two ever disagree on how many tokens there are, a problem is
    # placed at the start of the script rather than at the wrong token.
    starts = _token_starts(masked_text, lexer)
    if len(starts) != len(tokens):
        starts = [0] * len(tokens)

    # Operators termish refuses. shlex groups a run of operator
    # characters into one token (";;", "&>", "<<<"); an escaped one
    # ("\&") is a word, told apart by the backslash where it starts.
    for t, token in enumerate(tokens):
        if masked_text[starts[t] : starts[t] + 1] == "\\":
            continue
        if token == ";;":
            found.add(to_input(starts[t]), _CASE_END_ADVICE)
        elif token.startswith("<<<"):
            found.add(to_input(starts[t]), _HERE_STRING_ADVICE)
        elif "&" in token and token not in ("&&", ">&"):
            found.add(to_input(starts[t]), _BACKGROUND_ADVICE)

    # shlex splits the fd from the operator. Rejoin only bare digits
    # touching it in the shell text, so "echo 2 > f" keeps its argument.
    raw_tokens, raw_starts = tokens, starts
    tokens, starts = [], []
    for token, start in zip(raw_tokens, raw_starts):
        if (
            token in (">", ">>", ">&")
            and tokens
            and tokens[-1] in ("1", "2")
            and starts[-1] + 1 == start
            # The 1 in 2>&1>file already belongs to the merge.
            and not (len(tokens) >= 2 and tokens[-2] in _MERGES)
        ):
            tokens[-1] += token
        else:
            tokens.append(token)
            starts.append(start)

    script, _ = _parse_tokens(
        tokens, mask_map, heredocs, lambda t: to_input(starts[t]), found, captures
    )
    for offset in captures:
        found.add(offset, _SUBSTITUTION_ADVICE)
    found.raise_if_any()
    return script


def _parse_tokens(
    tokens: list[str],
    mask_map: dict[str, str],
    heredocs: dict[str, tuple[str, str]] | None,
    at: Callable[[int], int],
    found: _Diagnostics,
    captures: dict[int, Capture],
    *,
    in_loop: bool = False,
    start_index: int = 0,
    if_depth: int = 0,
    in_clause: bool = False,
) -> tuple[Script, int]:
    """
    Return the script and the index of its closing keyword or end of input.

    Structure:
    Script = Pipeline { (";" | "&&" | "||" | NEWLINE) Pipeline }*
    Pipeline = Command { "|" Command }* | "for" Name "in" Word* ";" "do" Script "done"
             | "if" Script "then" Script { "elif" Script "then" Script }* [ "else" Script ] "fi"
    Command = Word { Arg | Redirect }*

    ``at`` gives a token's offset in the script, by its index, for the
    problems ``found`` reports.
    """
    pipelines: list[Pipeline] = []
    operators: list[Operator] = []
    current_pipeline_cmds: list[Command] = []
    pending_op: Operator | None = None

    # Current command build state
    cmd_name: str | None = None
    cmd_start = 0
    cmd_args: list[str | Capture] = []
    cmd_redirects: list[Redirect] = []

    # The control-flow blocks open, innermost last: a block's opener is
    # reported, and the words that continue and close it ("do", "done",
    # "esac") are part of that report.
    blocks: list[str] = []

    def unmask(token: str) -> str:
        return unmask_quotes(token, mask_map)

    def check_command_word(word: str, t: int) -> None:
        """Report ``word`` (masked, in command position, token ``t``) if
        it's control flow, ``function``, or an assignment. Elsewhere
        these are ordinary arguments (``echo for``, ``grep -r done .``),
        and a quoted word never reaches here as itself: it is an opaque
        placeholder."""
        top = blocks[-1] if blocks else None

        def report(message: str) -> None:
            found.add(at(t), f"{word}: {message}")

        if in_loop and word in ("break", "continue"):
            report("not supported in for loops")
        elif word == "for":
            found.fail(at(t), "for: put pipes inside the loop")
        elif word in ("while", "until"):
            report(_LOOP_ADVICE)
            blocks.append("loop")
        elif word in ("do", "done"):
            if top != "loop":
                report(_LOOP_ADVICE)
            elif word == "done":
                blocks.pop()
        elif word == "if":
            found.fail(at(t), "if: put pipes inside the conditional")
        elif word in _IF_KEYWORDS:
            found.fail(at(t), f"{word}: unexpected conditional keyword")
        elif word == "case":
            report("control flow is not supported")
            blocks.append("case")
        elif word == "esac":
            if top != "case":
                report("control flow is not supported")
            else:
                blocks.pop()
        elif word == "function":
            report(_FUNCTION_ADVICE)
        elif _ASSIGNMENT.match(unmask(word)):
            if (
                current_pipeline_cmds
                or cmd_redirects
                or word.startswith("PWD=")
                or (
                    t + 1 < len(tokens) and tokens[t + 1] not in (";", "\n", "&&", "||")
                )
            ):
                found.add(at(t), f"{unmask(word)}: {_ASSIGNMENT_ADVICE}")

    def flush_command():
        nonlocal cmd_name, cmd_args, cmd_redirects
        if cmd_name:
            # ``name() { ... }`` -- the parenthesis pair follows the name
            # with no argument between, as either one token ("()") or two
            # ("(", ")").  A lone "(" elsewhere is left alone.
            if cmd_args[:1] == ["()"] or cmd_args[:2] == ["(", ")"]:
                found.add(cmd_start, f"{cmd_name}(): {_FUNCTION_ADVICE}")
            current_pipeline_cmds.append(
                Command(name=cmd_name, args=cmd_args, redirects=cmd_redirects)
            )
        cmd_name = None
        cmd_args = []
        cmd_redirects = []

    def flush_pipeline(op: Operator):
        nonlocal current_pipeline_cmds, pending_op
        flush_command()
        if current_pipeline_cmds:
            if pending_op is not None:
                operators.append(pending_op)
            name, sep, value = current_pipeline_cmds[0].name.partition("=")
            if sep and _ASSIGNMENT.match(current_pipeline_cmds[0].name):
                pipelines.append(
                    Pipeline(
                        commands=[], assignment=(name, captures.pop(cmd_start, value))
                    )
                )
            else:
                pipelines.append(Pipeline(commands=current_pipeline_cmds))
            pending_op = op
        current_pipeline_cmds = []

    def clause(start: int, opener: int) -> tuple[Script, int]:
        script, end = _parse_tokens(
            tokens,
            mask_map,
            heredocs,
            at,
            found,
            captures,
            in_loop=in_loop,
            start_index=start,
            if_depth=if_depth + 1,
            in_clause=True,
        )
        if not script.pipelines:
            found.fail(opener, "if: expected a nonempty command list")
        return script, end

    def append_compound(pipeline: Pipeline, end: int, label: str) -> int:
        nonlocal pending_op
        next_token = tokens[end] if end < len(tokens) else None
        if next_token not in (None, ";", "\n", "&&", "||"):
            found.fail(
                at(end),
                f"{label}, put pipes and redirects inside the "
                + ("loop" if pipeline.loop else "conditional"),
            )
        if pending_op is not None:
            operators.append(pending_op)
        pipelines.append(pipeline)
        pending_op = next_token if next_token in ("&&", "||") else ";"  # type: ignore[assignment]
        return end + 1 if next_token is not None else end

    def compound_context() -> str | None:
        if in_clause or (pipelines and pipelines[-1].conditional):
            return "if"
        if in_loop or (pipelines and pipelines[-1].loop):
            return "for"
        return None

    i = start_index
    while i < len(tokens):
        token = tokens[i]
        if in_clause and cmd_name is None and token in _IF_KEYWORDS:
            break
        here = at(i)
        i += 1

        if token == "if" and cmd_name is None:
            if if_depth >= 16:
                found.fail(here, "if: nesting exceeds 16 levels")
            if cmd_redirects:
                found.fail(here, "if: put redirects inside the conditional")
            branches = []
            while True:
                condition, i = clause(i, here)
                if i >= len(tokens) or tokens[i] != "then":
                    found.fail(here, "if: expected '; then' or a newline and 'then'")
                body, i = clause(i + 1, here)
                branches.append((condition, body))
                if i >= len(tokens) or tokens[i] != "elif":
                    break
                i += 1
            otherwise = None
            if i < len(tokens) and tokens[i] == "else":
                otherwise, i = clause(i + 1, here)
            if i >= len(tokens) or tokens[i] != "fi":
                found.fail(here, "if: expected '; fi' or a newline and 'fi'")
            i = append_compound(
                Pipeline(commands=[], conditional=Conditional(branches, otherwise)),
                i + 1,
                "if: expected a separator after 'fi'",
            )
            continue

        if token == "for" and cmd_name is None:
            if in_loop:
                found.fail(here, "for: nested loops are not supported")
            if cmd_redirects:
                found.fail(here, "for: put redirects inside the loop")
            syntax = "for: expected 'for NAME in WORDS; do COMMANDS; done'"
            if i + 1 >= len(tokens) or tokens[i + 1] != "in":
                found.fail(here, syntax)
            name = unmask(tokens[i])
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name == "PWD":
                found.fail(at(i), "for: expected a variable name other than PWD")
            i += 2
            words = []
            while i < len(tokens) and tokens[i] not in (";", "\n"):
                if re.search(r"[|&<>()]", tokens[i]):
                    found.fail(at(i), syntax)
                words.append(unmask(tokens[i]))
                i += 1
            i += 1
            while i < len(tokens) and tokens[i] == "\n":
                i += 1
            if i >= len(tokens) or tokens[i] != "do":
                found.fail(here, syntax)
            i += 1
            start = i
            # Only a bare done after a separator can close the body.
            while i < len(tokens):
                if tokens[i] == "done" and tokens[i - 1] in (";", "\n"):
                    break
                i += 1
            if i == len(tokens):
                found.fail(here, "for: expected '; done' or a newline and 'done'")
            body_script, _ = _parse_tokens(
                tokens[start:i],
                mask_map,
                heredocs,
                lambda t: at(start + t),
                found,
                captures,
                in_loop=True,
                if_depth=if_depth,
            )
            if not body_script.pipelines:
                found.fail(here, syntax)
            i = append_compound(
                Pipeline(commands=[], loop=ForLoop(name, words, body_script)),
                i + 1,
                "for: expected a separator after 'done'",
            )
            continue

        if token in (";", "\n", "&&", "||"):
            if cmd_name is None and (context := compound_context()):
                if token != "\n" or cmd_redirects:
                    found.fail(
                        here, f"{context}: expected a command before the separator"
                    )
            op: Operator = ";" if token == "\n" else token  # type: ignore[assignment]
            flush_pipeline(op)
            continue

        elif token == "|":
            flush_command()
            if not current_pipeline_cmds and not cmd_name:
                found.fail(here, "Unexpected pipe '|' before command")
            # Check for trailing pipe
            if i >= len(tokens):
                found.fail(here, "Unexpected end of input after '|'")
            next_token = tokens[i]
            if next_token in _REDIRECTS or next_token in _MERGES:
                # A redirect can precede the command after a pipe.
                continue
            i += 1
            if next_token in ("|", ";", "\n", "&&", "||"):
                found.fail(at(i - 1), f"Expected command after '|', got '{next_token}'")
            # It's a regular token — start the next command
            check_command_word(next_token, i - 1)
            cmd_name = unmask(next_token)
            cmd_start = at(i - 1)
            continue

        elif token == "<<":
            if i >= len(tokens):
                found.fail(here, "Expected delimiter after '<<'")
            key = tokens[i]
            i += 1
            entry = (heredocs or {}).get(key)
            if entry is None:
                found.fail(here, f"Expected heredoc after '<<', got '{key}'")
            delim, body = entry
            cmd_redirects.append(Redirect(type="<<", target=delim, content=body))
            continue

        elif token in _REDIRECTS:
            # Handle Redirect
            if i >= len(tokens):
                found.fail(here, f"Expected filename after '{token}'")
            target = tokens[i]
            i += 1
            # Check if target is another operator
            if target in _NON_TARGETS:
                found.fail(here, f"Expected filename after '{token}', got '{target}'")

            redirect = token.removeprefix("1")
            cmd_redirects.append(Redirect(type=redirect, target=unmask(target)))  # type: ignore[arg-type]
            continue

        elif token in _MERGES:
            # Only 2>&1 merges stderr into stdout; other merges are no-ops.
            if i >= len(tokens):
                found.fail(here, "Expected fd after '>&'")
            target_fd = tokens[i]
            i += 1
            if target_fd in _NON_TARGETS:
                found.fail(here, f"Expected fd after '>&', got '{target_fd}'")
            if token == "2>&" and target_fd == "1":
                cmd_redirects.append(Redirect(type="2>&1", target="1"))
            # else: discard — nothing to merge.
            continue

        else:
            # Regular word (Command Name or Argument)
            if cmd_name is None:
                check_command_word(token, i - 1)
                cmd_name = unmask(token)
                cmd_start = here
            else:
                if here in captures and _ASSIGNMENT.match(token):
                    found.fail(here, _SUBSTITUTION_ADVICE)
                cmd_args.append(captures.pop(here, unmask(token)))

    if cmd_name is None and (context := compound_context()):
        if pending_op in ("&&", "||") or cmd_redirects:
            found.fail(at(i - 1), f"{context}: expected a command after the operator")

    # Final flush — use ";" as a dummy op (won't be appended since there's no next pipeline)
    flush_pipeline(";")

    return Script(pipelines=pipelines, operators=operators), i
