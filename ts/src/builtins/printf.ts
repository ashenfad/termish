/**
 * `printf FORMAT [ARGUMENT...]`: C's printf as bash runs it.
 *
 * A conversion is `%[flags][width][.precision][length]conv`:
 * - flags `-` (left-align), `+` (sign), space (sign or space), `0`
 *   (zero-pad), `#` (alternate form: `0x`, a leading `0`, kept zeros);
 * - width and precision as digits, or `*` to take them from the next
 *   argument (a negative width left-aligns);
 * - length modifiers (`h`, `l`, `ll`, `L`, `j`, `z`, `t`) are accepted
 *   and ignored, as bash does;
 * - conversions `d i u o x X` (64-bit integers; a negative one is
 *   two's complement under `u o x X`), `e E f F g G` (doubles, rounded
 *   exactly as C rounds them), `s`, `c`, `b` (the argument's backslash
 *   escapes expanded; `\c` ends all output), `q` (quoted for the shell)
 *   and `%%`.
 *
 * The format is applied again while arguments remain; a missing one is
 * empty, or 0 for a number. An argument that isn't wholly a number
 * prints as its numeric prefix (0 if none) and makes printf exit 1, as
 * bash's does; one out of range is clamped, with a warning. Floats are
 * 64-bit doubles (bash's are `long double`, so the two can differ in
 * the last digits of a very precise conversion). At an unknown
 * conversion, what came before it is written and printf fails.
 */

import type { CommandHandler } from '../context'
import { TerminalError } from '../errors'

const FLAGS = '-+ 0#'
const LENGTH_MODIFIERS = 'hlLjzt'
const CONVERSIONS = 'diuoxXeEfFgGscbq'

/** Backslash escapes in the format, and in a `%b` argument. */
const ESCAPES: Readonly<Record<string, string>> = {
  a: '\x07',
  b: '\b',
  e: '\x1b',
  E: '\x1b',
  f: '\f',
  n: '\n',
  r: '\r',
  t: '\t',
  v: '\v',
  '\\': '\\',
  '"': '"',
  "'": "'",
}

const INT64_MIN = -(1n << 63n)
const INT64_MAX = (1n << 63n) - 1n
const UINT64 = 1n << 64n

interface Spec {
  flags: string
  width: number | '*' | null
  precision: number | '*' | null
  conv: string
}

type Item = { lit: string } | { spec: Spec } | { error: string }

/** What a conversion reports beside its text. */
interface Notes {
  /** Make printf exit 1 (an invalid number). */
  errors: string[]
  /** Leave the exit status alone (a number out of range). */
  warnings: string[]
}

/** Ends all output: `text` is written first. Thrown by `%b`'s `\c` and
 *  by an invalid conversion. */
class StopOutput extends Error {
  constructor(readonly text: string) {
    super('printf: output stopped')
  }
}

export const printf: CommandHandler = async (ctx) => {
  let args = ctx.args
  // `--` ends the options, of which there are none.
  if (args[0] === '--') args = args.slice(1)
  if (args.length === 0) throw new TerminalError('printf: usage: printf FORMAT [ARGUMENT]...')
  const items = parseFormat(args[0] as string)
  const operands = args.slice(1)
  const notes: Notes = { errors: [], warnings: [] }
  const takes = items.some((it) => 'spec' in it)

  let pos = 0
  const next = (): string | undefined => operands[pos++]
  let out = ''
  try {
    for (;;) {
      const start = pos
      for (const it of items) {
        if ('lit' in it) {
          out += it.lit
        } else if ('error' in it) {
          notes.errors.push(it.error)
          throw new StopOutput('')
        } else {
          out += convert(it.spec, next, notes)
        }
      }
      if (!takes || pos >= operands.length || pos === start) break
    }
  } catch (e) {
    if (!(e instanceof StopOutput)) throw e
    out += e.text
  }
  ctx.stdout.write(out)
  const stderr = [...notes.warnings, ...notes.errors].join('\n')
  if (notes.errors.length > 0) return { exitCode: 1, stderr }
  return stderr === '' ? undefined : { exitCode: 0, stderr }
}

/** Split the format into literal text and conversions, its escapes
 *  expanded. An invalid conversion ends the list as an error item, so
 *  the text before it is still written. */
function parseFormat(fmt: string): Item[] {
  const items: Item[] = []
  let lit = ''
  let i = 0
  while (i < fmt.length) {
    const c = fmt[i] as string
    if (c === '\\') {
      const [text, used] = expandEscape(fmt, i, false)
      lit += text
      i += used
      continue
    }
    if (c !== '%') {
      lit += c
      i++
      continue
    }
    if (fmt[i + 1] === '%') {
      lit += '%'
      i += 2
      continue
    }
    let j = i + 1
    let flags = ''
    while (j < fmt.length && FLAGS.includes(fmt[j] as string)) flags += fmt[j++]
    let width: Spec['width'] = null
    if (fmt[j] === '*') {
      width = '*'
      j++
    } else {
      const m = /^\d+/.exec(fmt.slice(j))
      if (m) {
        width = Number(m[0])
        j += m[0].length
      }
    }
    let precision: Spec['precision'] = null
    if (fmt[j] === '.') {
      j++
      if (fmt[j] === '*') {
        precision = '*'
        j++
      } else {
        const m = /^\d*/.exec(fmt.slice(j)) as RegExpExecArray
        precision = m[0] === '' ? 0 : Number(m[0])
        j += m[0].length
      }
    }
    while (j < fmt.length && LENGTH_MODIFIERS.includes(fmt[j] as string)) j++
    const conv = fmt[j]
    if (lit !== '') items.push({ lit })
    lit = ''
    if (conv === undefined || !CONVERSIONS.includes(conv)) {
      const spec = fmt.slice(i, conv === undefined ? j : j + 1)
      items.push({ error: `printf: ${spec}: invalid conversion specification` })
      return items
    }
    items.push({ spec: { flags, width, precision, conv } })
    i = j + 1
  }
  if (lit !== '') items.push({ lit })
  return items
}

/**
 * Expand the escape at `s[i]` (a backslash): the named ones, `\xHH`,
 * `\uHHHH`, `\UHHHHHHHH`, and octal (up to three digits, or `\0` and up
 * to three more in a `%b` argument). One with no meaning keeps its
 * backslash.
 */
function expandEscape(s: string, i: number, inArg: boolean): [string, number] {
  const ch = s[i + 1]
  if (ch === undefined) return ['\\', 1]
  const named = ESCAPES[ch]
  if (named !== undefined) return [named, 2]
  const hexDigits = ch === 'x' ? 2 : ch === 'u' ? 4 : ch === 'U' ? 8 : 0
  if (hexDigits > 0) {
    const m = new RegExp(`^[0-9a-fA-F]{1,${hexDigits}}`).exec(s.slice(i + 2))
    if (!m) return [`\\${ch}`, 2]
    const code = Number.parseInt(m[0], 16)
    return [ch === 'x' ? String.fromCharCode(code) : String.fromCodePoint(code), 2 + m[0].length]
  }
  if (/[0-7]/.test(ch)) {
    const from = inArg && ch === '0' ? i + 2 : i + 1
    const m = /^[0-7]{0,3}/.exec(s.slice(from)) as RegExpExecArray
    const digits = m[0] === '' ? '0' : m[0]
    return [String.fromCharCode(Number.parseInt(digits, 8) & 0xff), from - i + m[0].length]
  }
  return [`\\${ch}`, 2]
}

/** A `%b` argument with its escapes expanded; `\c` stops all output. */
function expandArg(s: string): string {
  let out = ''
  for (let i = 0; i < s.length; ) {
    if (s[i] === '\\') {
      if (s[i + 1] === 'c') throw new StopOutput(out)
      const [text, used] = expandEscape(s, i, true)
      out += text
      i += used
    } else {
      out += s[i++]
    }
  }
  return out
}

function convert(spec: Spec, next: () => string | undefined, notes: Notes): string {
  let flags = spec.flags
  let width = 0
  if (spec.width === '*') {
    width = Number(parseInt64(next(), notes))
    if (width < 0) {
      flags += '-'
      width = -width
    }
  } else if (spec.width !== null) {
    width = spec.width
  }
  let precision: number | null
  if (spec.precision === '*') {
    const p = Number(parseInt64(next(), notes))
    precision = p < 0 ? null : p
  } else {
    precision = spec.precision
  }
  const arg = next()
  const conv = spec.conv
  let body: string
  let zeroPadOk = false
  switch (conv) {
    case 's':
    case 'b': {
      let text = arg ?? ''
      if (conv === 'b') {
        try {
          text = expandArg(text)
        } catch (e) {
          if (!(e instanceof StopOutput) || precision === null) throw e
          throw new StopOutput(pad([...e.text].slice(0, precision).join(''), width, flags, false))
        }
      }
      body = precision === null ? text : [...text].slice(0, precision).join('')
      break
    }
    case 'q':
      // Precision cuts the quoted text, as bash's does (`%.2q` of `a b`
      // is `a\\`).
      body = shellQuote(arg ?? '')
      if (precision !== null) body = [...body].slice(0, precision).join('')
      break
    case 'c':
      // An empty or missing argument is a NUL byte, as in bash.
      body = [...(arg ?? '')][0] ?? '\0'
      break
    case 'd':
    case 'i':
    case 'u':
    case 'o':
    case 'x':
    case 'X':
      body = formatInt(parseInt64(arg, notes, conv !== 'd' && conv !== 'i'), conv, flags, precision)
      zeroPadOk = precision === null
      break
    default: {
      const x = parseDouble(arg, notes)
      body = formatFloat(x, conv, flags, precision)
      zeroPadOk = Number.isFinite(x)
    }
  }
  return pad(body, width, flags, zeroPadOk)
}

function pad(body: string, width: number, flags: string, zeroPadOk: boolean): string {
  const len = [...body].length
  if (len >= width) return body
  const fill = width - len
  if (flags.includes('-')) return body + ' '.repeat(fill)
  if (zeroPadOk && flags.includes('0')) {
    // Zeros go after any sign and `0x` prefix.
    const m = /^([+\- ]?(?:0[xX])?)(.*)$/s.exec(body) as RegExpExecArray
    return `${m[1]}${'0'.repeat(fill)}${m[2]}`
  }
  return ' '.repeat(fill) + body
}

// ---------- numbers from arguments

/** Report `arg` unless all of it was read (trailing blanks aside). */
function checkRest(arg: string, rest: string, notes: Notes): void {
  if (rest.trim() !== '') notes.errors.push(`printf: ${arg}: invalid number`)
}

/** An argument as a 64-bit integer: decimal, `0x` hex, leading-zero
 *  octal, or `'c` for a character's code. What follows a valid prefix
 *  is an error (the prefix is used); out of range is clamped, with a
 *  warning. `unsigned` reads it as `u o x X` do, as bash's strtoumax:
 *  up to 2^64 - 1, and a negative one wrapped modulo 2^64. */
function parseInt64(arg: string | undefined, notes: Notes, unsigned = false): bigint {
  // missing, or empty: 0, as bash takes it
  if (arg === undefined || arg === '') return 0n
  if (/^['"]/.test(arg)) return BigInt(arg.codePointAt(1) ?? 0)
  const m = /^\s*([+-]?)(0[xX][0-9a-fA-F]+|0[0-7]*|[1-9][0-9]*)/.exec(arg)
  if (!m) {
    notes.errors.push(`printf: ${arg}: invalid number`)
    return 0n
  }
  checkRest(arg, arg.slice(m[0].length), notes)
  const digits = m[2] as string
  const magnitude = /^0[xX]/.test(digits)
    ? BigInt(digits)
    : digits.startsWith('0') && digits.length > 1
      ? BigInt(`0o${digits.slice(1)}`)
      : BigInt(digits)
  if (unsigned) {
    if (magnitude > UINT64 - 1n) {
      notes.warnings.push(`printf: warning: ${arg}: Numerical result out of range`)
      return UINT64 - 1n
    }
    return m[1] === '-' ? (UINT64 - magnitude) % UINT64 : magnitude
  }
  const n = m[1] === '-' ? -magnitude : magnitude
  if (n > INT64_MAX || n < INT64_MIN) {
    notes.warnings.push(`printf: warning: ${arg}: Numerical result out of range`)
    return n > INT64_MAX ? INT64_MAX : INT64_MIN
  }
  return n
}

/** An argument as a double, read as far as it is a number. */
function parseDouble(arg: string | undefined, notes: Notes): number {
  // missing, or empty: 0, as bash takes it
  if (arg === undefined || arg === '') return 0
  if (/^['"]/.test(arg)) return arg.codePointAt(1) ?? 0
  const m =
    /^\s*([+-]?)(infinity|inf|nan|0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)/i.exec(
      arg,
    )
  if (!m) {
    notes.errors.push(`printf: ${arg}: invalid number`)
    return 0
  }
  checkRest(arg, arg.slice(m[0].length), notes)
  const body = (m[2] as string).toLowerCase()
  const value = body.startsWith('inf')
    ? Number.POSITIVE_INFINITY
    : body === 'nan'
      ? Number.NaN
      : body.startsWith('0x')
        ? Number(BigInt(body))
        : Number(body)
  return m[1] === '-' ? -value : value
}

// ---------- integers

function formatInt(n: bigint, conv: string, flags: string, precision: number | null): string {
  let sign = ''
  let v = n
  if (conv === 'd' || conv === 'i') {
    if (n < 0n) {
      sign = '-'
      v = -n
    } else if (flags.includes('+')) sign = '+'
    else if (flags.includes(' ')) sign = ' '
  } else if (n < 0n) {
    v = UINT64 + n
  }
  const base = conv === 'o' ? 8 : conv === 'x' || conv === 'X' ? 16 : 10
  let digits = v.toString(base)
  if (conv === 'X') digits = digits.toUpperCase()
  if (precision !== null)
    digits = precision === 0 && v === 0n ? '' : digits.padStart(precision, '0')
  let prefix = ''
  if (flags.includes('#')) {
    if (conv === 'o' && !digits.startsWith('0')) digits = `0${digits}`
    if ((conv === 'x' || conv === 'X') && v !== 0n) prefix = conv === 'x' ? '0x' : '0X'
  }
  return sign + prefix + digits
}

// ---------- floats

function formatFloat(x: number, conv: string, flags: string, precision: number | null): string {
  const upper = conv === 'E' || conv === 'F' || conv === 'G'
  const neg = x < 0 || Object.is(x, -0)
  const sign = neg ? '-' : flags.includes('+') ? '+' : flags.includes(' ') ? ' ' : ''
  if (!Number.isFinite(x)) {
    const word = Number.isNaN(x) ? 'nan' : 'inf'
    return sign + (upper ? word.toUpperCase() : word)
  }
  const alt = flags.includes('#')
  const p = precision ?? 6
  const exact = exactDecimal(Math.abs(x))
  let body: string
  if (conv === 'f' || conv === 'F') {
    body = fixed(exact, p, alt)
  } else if (conv === 'e' || conv === 'E') {
    body = scientific(exact, p, alt)
  } else {
    // %g: scientific when the exponent is below -4 or at least the
    // precision; trailing zeros dropped unless `#`.
    const P = p === 0 ? 1 : p
    const exponent = roundSignificant(exact, P).exponent
    body =
      exponent < -4 || exponent >= P
        ? scientific(exact, P - 1, alt)
        : fixed(exact, P - 1 - exponent, alt)
    if (!alt) body = stripZeros(body)
  }
  return sign + (upper ? body.toUpperCase() : body)
}

/** A non-negative double's exact value: `0.digits × 10^point`, with
 *  `digits` free of leading and trailing zeros (empty for zero). */
interface Exact {
  digits: string
  point: number
}

function exactDecimal(x: number): Exact {
  if (x === 0) return { digits: '', point: 0 }
  const view = new DataView(new ArrayBuffer(8))
  view.setFloat64(0, x)
  const hi = view.getUint32(0)
  const lo = view.getUint32(4)
  const exp = (hi >>> 20) & 0x7ff
  let mant = (BigInt(hi & 0xfffff) << 32n) | BigInt(lo)
  let e2: number
  if (exp === 0) {
    e2 = -1074
  } else {
    mant |= 1n << 52n
    e2 = exp - 1075
  }
  let digits: string
  let point: number
  if (e2 >= 0) {
    digits = (mant << BigInt(e2)).toString()
    point = digits.length
  } else {
    // mant / 2^k = mant × 5^k / 10^k
    digits = (mant * 5n ** BigInt(-e2)).toString()
    point = digits.length + e2
  }
  return { digits: digits.replace(/0+$/, ''), point }
}

/** Round `digits` to its first `keep` digits, half to even (the value
 *  is exact, so a tie is a real one). `carry` means rounding up added a
 *  digit, which the caller reads as a raised point. */
function roundDigits(digits: string, keep: number): { kept: string; carry: boolean } {
  if (keep < 0) return { kept: '', carry: false }
  if (digits.length <= keep) return { kept: digits.padEnd(keep, '0'), carry: false }
  const head = digits.slice(0, keep)
  const rest = digits.slice(keep)
  const first = rest[0] as string
  let up: boolean
  if (first > '5') up = true
  else if (first < '5') up = false
  else if (/[1-9]/.test(rest.slice(1))) up = true
  else up = keep > 0 ? Number(head[keep - 1]) % 2 === 1 : false
  if (!up) return { kept: head, carry: false }
  if (head === '') return { kept: '1', carry: true }
  const bumped = (BigInt(head) + 1n).toString().padStart(keep, '0')
  return { kept: bumped, carry: bumped.length > keep }
}

function fixed(x: Exact, prec: number, alt: boolean): string {
  const { kept, carry } = roundDigits(x.digits, x.point + prec)
  // `kept` holds the digits from the first significant one; place the point.
  let intLen = x.point + (carry ? 1 : 0)
  let all = kept
  if (intLen <= 0) {
    all = '0'.repeat(-intLen + 1) + all
    intLen = 1
  }
  all = all.padEnd(intLen + prec, '0')
  const intPart = all.slice(0, intLen).replace(/^0+(?=\d)/, '')
  const frac = all.slice(intLen, intLen + prec)
  return prec > 0 ? `${intPart}.${frac}` : alt ? `${intPart}.` : intPart
}

function roundSignificant(x: Exact, sig: number): { mantissa: string; exponent: number } {
  if (x.digits === '') return { mantissa: '0'.repeat(sig), exponent: 0 }
  const { kept, carry } = roundDigits(x.digits, sig)
  return carry
    ? { mantissa: kept.slice(0, sig), exponent: x.point }
    : { mantissa: kept, exponent: x.point - 1 }
}

function scientific(x: Exact, prec: number, alt: boolean): string {
  const { mantissa, exponent } = roundSignificant(x, prec + 1)
  const lead = mantissa[0] as string
  const rest = mantissa.slice(1)
  const exp = `e${exponent < 0 ? '-' : '+'}${String(Math.abs(exponent)).padStart(2, '0')}`
  return `${lead}${rest !== '' ? `.${rest}` : alt ? '.' : ''}${exp}`
}

function stripZeros(s: string): string {
  const m = /^([^eE]*?)(\.\d*?)0*([eE].*)?$/.exec(s)
  if (!m) return s
  const frac = (m[2] as string) === '.' ? '' : (m[2] as string)
  return `${m[1]}${frac}${m[3] ?? ''}`
}

// ---------- %q

const isControl = (ch: string): boolean => {
  const code = ch.codePointAt(0) as number
  return code < 0x20 || code === 0x7f
}

/** Quote `s` for the shell as bash's `%q` does: unchanged when nothing
 *  in it is special, `$'...'` when it holds control characters, and
 *  otherwise each special character backslash-escaped. */
function shellQuote(s: string): string {
  if (s === '') return "''"
  if ([...s].some(isControl)) {
    const named: Readonly<Record<string, string>> = {
      '\n': '\\n',
      '\t': '\\t',
      '\r': '\\r',
      '\x07': '\\a',
      '\b': '\\b',
      '\f': '\\f',
      '\v': '\\v',
      '\x1b': '\\E',
      "'": "\\'",
      '\\': '\\\\',
    }
    let out = ''
    for (const ch of s) {
      const code = ch.codePointAt(0) as number
      out += named[ch] ?? (isControl(ch) ? `\\${code.toString(8).padStart(3, '0')}` : ch)
    }
    return `$'${out}'`
  }
  let out = ''
  for (const [k, ch] of [...s].entries()) {
    out += /[A-Za-z0-9_@%+=:,./-]/.test(ch) || (ch === '~' && k > 0) ? ch : `\\${ch}`
  }
  return out
}
