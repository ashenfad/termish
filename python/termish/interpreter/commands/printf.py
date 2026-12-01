"""``printf FORMAT [ARGUMENT...]``: C's printf as bash runs it.

A conversion is ``%[flags][width][.precision][length]conv``:

- flags ``-`` (left-align), ``+`` (sign), space (sign or space), ``0``
  (zero-pad), ``#`` (alternate form: ``0x``, a leading ``0``, kept zeros);
- width and precision as digits, or ``*`` to take them from the next
  argument (a negative width left-aligns);
- length modifiers (``h``, ``l``, ``ll``, ``L``, ``j``, ``z``, ``t``) are
  accepted and ignored, as bash does;
- conversions ``d i u o x X`` (64-bit integers; a negative one is two's
  complement under ``u o x X``), ``e E f F g G`` (doubles, rounded as C
  rounds them), ``s``, ``c``, ``b`` (the argument's backslash escapes
  expanded; ``\\c`` ends all output), ``q`` (quoted for the shell) and
  ``%%``.

The format is applied again while arguments remain; a missing one is
empty, or 0 for a number. An argument that isn't wholly a number prints
as its numeric prefix (0 if none) and makes printf exit 1, as bash's
does; one out of range is clamped, with a warning. Floats are doubles
(bash's are ``long double``, so the two can differ in the last digits of
a very precise conversion). At an unknown conversion, what came before
it is written and printf fails.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from termish.context import CommandContext, CommandResult
from termish.errors import TerminalError

_FLAGS = "-+ 0#"
_LENGTH_MODIFIERS = "hlLjzt"
_CONVERSIONS = "diuoxXeEfFgGscbq"

#: Backslash escapes in the format, and in a ``%b`` argument.
_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "E": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
    '"': '"',
    "'": "'",
}

_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1
_UINT64 = 1 << 64

_INT_PREFIX = re.compile(r"\s*([+-]?)(0[xX][0-9a-fA-F]+|0[0-7]*|[1-9][0-9]*)")
_FLOAT_PREFIX = re.compile(
    r"\s*([+-]?)(infinity|inf|nan|0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)",
    re.IGNORECASE,
)
_SAFE = re.compile(r"[A-Za-z0-9_@%+=:,./-]")


@dataclass
class _Spec:
    flags: str
    width: int | str | None  # "*" for an argument
    precision: int | str | None
    conv: str


@dataclass
class _Notes:
    #: make printf exit 1 (an invalid number)
    errors: list[str] = field(default_factory=list)
    #: leave the exit status alone (a number out of range)
    warnings: list[str] = field(default_factory=list)


class _StopOutput(Exception):
    """Ends all output: ``text`` is written first. Raised by ``%b``'s
    ``\\c`` and by an invalid conversion."""

    def __init__(self, text: str) -> None:
        super().__init__("printf: output stopped")
        self.text = text


def printf(ctx: CommandContext) -> CommandResult | None:
    """Write formatted output — no trailing newline is ever added."""
    args = ctx.args
    # ``--`` ends the options, of which there are none.
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        raise TerminalError("printf: usage: printf FORMAT [ARGUMENT]...")
    items = _parse_format(args[0])
    operands = args[1:]
    notes = _Notes()
    takes = any(isinstance(it, _Spec) for it in items)

    pos = 0

    def next_arg() -> str | None:
        nonlocal pos
        value = operands[pos] if pos < len(operands) else None
        pos += 1
        return value

    out: list[str] = []
    try:
        while True:
            start = pos
            for it in items:
                if isinstance(it, _Spec):
                    out.append(_convert(it, next_arg, notes))
                elif isinstance(it, tuple):  # ("error", message)
                    notes.errors.append(it[1])
                    raise _StopOutput("")
                else:
                    out.append(it)
            if not takes or pos >= len(operands) or pos == start:
                break
    except _StopOutput as stop:
        out.append(stop.text)
    ctx.stdout.write("".join(out))
    stderr = "\n".join(notes.warnings + notes.errors)
    if notes.errors:
        return CommandResult(exit_code=1, stderr=stderr)
    return CommandResult(exit_code=0, stderr=stderr) if stderr else None


def _parse_format(fmt: str) -> list[str | _Spec | tuple[str, str]]:
    """Split the format into literal text and conversions, its escapes
    expanded. An invalid conversion ends the list as an error, so the
    text before it is still written."""
    items: list[str | _Spec | tuple[str, str]] = []
    lit: list[str] = []
    i = 0
    n = len(fmt)
    while i < n:
        c = fmt[i]
        if c == "\\":
            text, used = _expand_escape(fmt, i, in_arg=False)
            lit.append(text)
            i += used
            continue
        if c != "%":
            lit.append(c)
            i += 1
            continue
        if fmt[i + 1 : i + 2] == "%":
            lit.append("%")
            i += 2
            continue
        j = i + 1
        flags = ""
        while j < n and fmt[j] in _FLAGS:
            flags += fmt[j]
            j += 1
        width: int | str | None = None
        if fmt[j : j + 1] == "*":
            width = "*"
            j += 1
        else:
            m = re.match(r"\d+", fmt[j:])
            if m:
                width = int(m.group())
                j += len(m.group())
        precision: int | str | None = None
        if fmt[j : j + 1] == ".":
            j += 1
            if fmt[j : j + 1] == "*":
                precision = "*"
                j += 1
            else:
                m = re.match(r"\d*", fmt[j:])
                digits = m.group() if m else ""
                precision = int(digits) if digits else 0
                j += len(digits)
        while j < n and fmt[j] in _LENGTH_MODIFIERS:
            j += 1
        if lit:
            items.append("".join(lit))
            lit = []
        conv = fmt[j : j + 1]
        if not conv or conv not in _CONVERSIONS:
            spec = fmt[i : j + 1] if conv else fmt[i:j]
            items.append(("error", f"printf: {spec}: invalid conversion specification"))
            return items
        items.append(_Spec(flags, width, precision, conv))
        i = j + 1
    if lit:
        items.append("".join(lit))
    return items


def _expand_escape(s: str, i: int, in_arg: bool) -> tuple[str, int]:
    """Expand the escape at ``s[i]`` (a backslash): the named ones,
    ``\\xHH``, ``\\uHHHH``, ``\\UHHHHHHHH``, and octal (up to three
    digits, or ``\\0`` and up to three more in a ``%b`` argument). One
    with no meaning keeps its backslash."""
    if i + 1 >= len(s):
        return "\\", 1
    ch = s[i + 1]
    if ch in _ESCAPES:
        return _ESCAPES[ch], 2
    hex_digits = {"x": 2, "u": 4, "U": 8}.get(ch, 0)
    if hex_digits:
        m = re.match(rf"[0-9a-fA-F]{{1,{hex_digits}}}", s[i + 2 :])
        if not m:
            return "\\" + ch, 2
        return chr(int(m.group(), 16)), 2 + len(m.group())
    if ch in "01234567":
        start = i + 2 if in_arg and ch == "0" else i + 1
        m = re.match(r"[0-7]{0,3}", s[start:])
        digits = m.group() if m else ""
        return chr(int(digits or "0", 8) & 0xFF), start - i + len(digits)
    return "\\" + ch, 2


def _expand_arg(s: str) -> str:
    """A ``%b`` argument with its escapes expanded; ``\\c`` stops all
    output."""
    out: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "\\":
            if s[i + 1 : i + 2] == "c":
                raise _StopOutput("".join(out))
            text, used = _expand_escape(s, i, in_arg=True)
            out.append(text)
            i += used
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _convert(spec: _Spec, next_arg, notes: _Notes) -> str:
    flags = spec.flags
    width = 0
    if spec.width == "*":
        width = _parse_int(next_arg(), notes)
        if width < 0:
            flags += "-"
            width = -width
    elif spec.width is not None:
        width = int(spec.width)
    precision: int | None
    if spec.precision == "*":
        p = _parse_int(next_arg(), notes)
        precision = None if p < 0 else p
    else:
        precision = spec.precision  # type: ignore[assignment]
    arg = next_arg()
    conv = spec.conv
    zero_pad_ok = False
    if conv in "sb":
        text = arg or ""
        if conv == "b":
            try:
                text = _expand_arg(text)
            except _StopOutput as stop:
                if precision is None:
                    raise
                raise _StopOutput(_pad(stop.text[:precision], width, flags, False))
        body = text if precision is None else text[:precision]
    elif conv == "q":
        # Precision cuts the quoted text, as bash's does (`%.2q` of
        # `a b` is `a\`).
        body = _shell_quote(arg or "")
        if precision is not None:
            body = body[:precision]
    elif conv == "c":
        # An empty or missing argument is a NUL byte, as in bash.
        body = (arg or "\0")[:1]
    elif conv in "diuoxX":
        body = _format_int(
            _parse_int(arg, notes, unsigned=conv not in "di"), conv, flags, precision
        )
        zero_pad_ok = precision is None
    else:
        x = _parse_float(arg, notes)
        body = _format_float(x, conv, flags, precision)
        zero_pad_ok = math.isfinite(x)
    return _pad(body, width, flags, zero_pad_ok)


def _pad(body: str, width: int, flags: str, zero_pad_ok: bool) -> str:
    if len(body) >= width:
        return body
    fill = width - len(body)
    if "-" in flags:
        return body + " " * fill
    if zero_pad_ok and "0" in flags:
        # Zeros go after any sign and 0x prefix.
        m = re.match(r"([+\- ]?(?:0[xX])?)(.*)", body, re.DOTALL)
        assert m is not None
        return m.group(1) + "0" * fill + m.group(2)
    return " " * fill + body


# ---------- numbers from arguments


def _check_rest(arg: str, rest: str, notes: _Notes) -> None:
    """Report ``arg`` unless all of it was read (trailing blanks aside)."""
    if rest.strip():
        notes.errors.append(f"printf: {arg}: invalid number")


def _parse_int(arg: str | None, notes: _Notes, unsigned: bool = False) -> int:
    """An argument as a 64-bit integer: decimal, ``0x`` hex, leading-zero
    octal, or ``'c`` for a character's code. What follows a valid prefix
    is an error (the prefix is used); out of range is clamped, with a
    warning. ``unsigned`` reads it as ``u o x X`` do, as bash's
    strtoumax: up to 2^64 - 1, and a negative one wrapped modulo 2^64."""
    if not arg:  # missing, or empty: 0, as bash takes it
        return 0
    if arg[:1] in ("'", '"'):
        return ord(arg[1]) if len(arg) > 1 else 0
    m = _INT_PREFIX.match(arg)
    if not m:
        notes.errors.append(f"printf: {arg}: invalid number")
        return 0
    _check_rest(arg, arg[m.end() :], notes)
    digits = m.group(2)
    if digits[:2] in ("0x", "0X"):
        magnitude = int(digits, 16)
    elif digits.startswith("0") and len(digits) > 1:
        magnitude = int(digits[1:], 8)
    else:
        magnitude = int(digits)
    if unsigned:
        if magnitude > _UINT64 - 1:
            notes.warnings.append(
                f"printf: warning: {arg}: Numerical result out of range"
            )
            return _UINT64 - 1
        return (_UINT64 - magnitude) % _UINT64 if m.group(1) == "-" else magnitude
    n = -magnitude if m.group(1) == "-" else magnitude
    if n > _INT64_MAX or n < _INT64_MIN:
        notes.warnings.append(f"printf: warning: {arg}: Numerical result out of range")
        return _INT64_MAX if n > _INT64_MAX else _INT64_MIN
    return n


def _parse_float(arg: str | None, notes: _Notes) -> float:
    """An argument as a double, read as far as it is a number."""
    if not arg:  # missing, or empty: 0, as bash takes it
        return 0.0
    if arg[:1] in ("'", '"'):
        return float(ord(arg[1])) if len(arg) > 1 else 0.0
    m = _FLOAT_PREFIX.match(arg)
    if not m:
        notes.errors.append(f"printf: {arg}: invalid number")
        return 0.0
    _check_rest(arg, arg[m.end() :], notes)
    body = m.group(2).lower()
    if body.startswith("inf"):
        value = math.inf
    elif body == "nan":
        value = math.nan
    elif body.startswith("0x"):
        value = float(int(body, 16))
    else:
        value = float(body)
    return -value if m.group(1) == "-" else value


# ---------- formatting


def _format_int(n: int, conv: str, flags: str, precision: int | None) -> str:
    sign = ""
    v = n
    if conv in "di":
        if n < 0:
            sign, v = "-", -n
        elif "+" in flags:
            sign = "+"
        elif " " in flags:
            sign = " "
    elif n < 0:
        v = _UINT64 + n
    if conv == "o":
        digits = format(v, "o")
    elif conv in "xX":
        digits = format(v, conv)
    else:
        digits = str(v)
    if precision is not None:
        digits = "" if precision == 0 and v == 0 else digits.rjust(precision, "0")
    prefix = ""
    if "#" in flags:
        if conv == "o" and not digits.startswith("0"):
            digits = "0" + digits
        if conv in "xX" and v != 0:
            prefix = "0x" if conv == "x" else "0X"
    return sign + prefix + digits


def _format_float(x: float, conv: str, flags: str, precision: int | None) -> str:
    """Python's %-formatting is C's for doubles (rounding included); the
    flags it shares with C pass through, width is applied by the caller."""
    spec = "%" + "".join(f for f in "+ #" if f in flags)
    if precision is not None:
        spec += f".{precision}"
    return (spec + conv) % x


def _shell_quote(s: str) -> str:
    """Quote ``s`` for the shell as bash's ``%q`` does: unchanged when
    nothing in it is special, ``$'...'`` when it holds control
    characters, and otherwise each special character backslash-escaped."""
    if not s:
        return "''"
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in s):
        named = {
            "\n": "\\n",
            "\t": "\\t",
            "\r": "\\r",
            "\a": "\\a",
            "\b": "\\b",
            "\f": "\\f",
            "\v": "\\v",
            "\x1b": "\\E",
            "'": "\\'",
            "\\": "\\\\",
        }
        body = "".join(
            named.get(ch)
            or (f"\\{ord(ch):03o}" if ord(ch) < 0x20 or ord(ch) == 0x7F else ch)
            for ch in s
        )
        return f"$'{body}'"
    return "".join(
        ch if _SAFE.match(ch) or (ch == "~" and k > 0) else "\\" + ch
        for k, ch in enumerate(s)
    )
