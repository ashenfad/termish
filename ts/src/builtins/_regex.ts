/**
 * POSIX basic regular expressions (BRE), read into JavaScript `RegExp`
 * syntax. Ported from termish-py's `_regex`.
 *
 * `grep` and `sed` without `-E` take BRE, the syntax agents write when
 * they write GNU commands, and its escaping is roughly the reverse of
 * JavaScript's: `\(`, `\{`, `\|`, `\+` and `\?` are operators while their
 * bare forms are literal characters. Handed to `RegExp` unchanged, the
 * operators read as literals, so `s/a\+/X/` matched nothing, and a bare
 * `(` was a syntax error rather than a parenthesis.
 *
 * Extended grep patterns need only the POSIX bracket classes translated.
 */

// C locale ranges, for use inside a larger bracket expression.
const classes = new Map([
  ['alnum', 'A-Za-z0-9'],
  ['alpha', 'A-Za-z'],
  ['blank', ' \\t'],
  ['cntrl', '\\x00-\\x1f\\x7f'],
  ['digit', '0-9'],
  ['graph', '\\x21-\\x7e'],
  ['lower', 'a-z'],
  ['print', '\\x20-\\x7e'],
  ['punct', '\\x21-\\x2f\\x3a-\\x40\\x5b-\\x60\\x7b-\\x7e'],
  ['space', ' \\t\\n\\r\\f\\v'],
  ['upper', 'A-Z'],
  ['xdigit', 'A-Fa-f0-9'],
])

/** Escaped in BRE they are operators; bare, they are literal characters. */
const SWAPPED = '(){}|+?'

/**
 * Translate a POSIX BRE `pattern` into a JavaScript regex source.
 *
 * Outside a bracket expression:
 * - `\( \) \{ \} \| \+ \?` become `( ) { } | + ?`, and their bare forms
 *   become escaped literals;
 * - `*` is literal where nothing precedes it: at the start of the
 *   pattern, of a group, or of an alternative (and after a leading `^`);
 * - `^` anchors only at those same starting points, and `$` only at the
 *   end of the pattern, of a group or of an alternative; anywhere else
 *   each is a literal character;
 * - `\<` and `\>` (GNU's start and end of a word) become `\b(?=\w)` and
 *   `\b(?<=\w)`: a bare `\b` would match either edge;
 * - every other escape (`\1`-`\9`, `\.`, `\*`, `\w`) is kept as it is,
 *   since it means the same to `RegExp`.
 *
 * Inside `[...]` a backslash is a literal character, as in BRE, and a
 * `]` right after `[` or `[^` is a member rather than the end.
 */
export function breToJs(pattern: string): string {
  return posixToJs(pattern, false)
}

export function posixToJs(pattern: string, extended: boolean): string {
  if (extended && !pattern.includes('[:')) return pattern
  const out: string[] = []
  const n = pattern.length
  let i = 0
  // True where nothing precedes this position in the current
  // alternative: `*` is literal here and `^` anchors.
  let atStart = true
  while (i < n) {
    const ch = pattern[i] as string
    if (ch === '[') {
      i = bracket(pattern, i, out, extended)
      atStart = false
      continue
    }
    if (extended) {
      const end = i + (ch === '\\' ? 2 : 1)
      out.push(pattern.slice(i, end))
      i = end
      continue
    }
    if (ch === '\\') {
      if (i + 1 >= n) {
        out.push('\\\\') // a trailing backslash is literal
        i++
        continue
      }
      const next = pattern[i + 1] as string
      i += 2
      if (SWAPPED.includes(next)) {
        out.push(next)
        atStart = next === '(' || next === '|'
      } else if (next === '<') {
        out.push('\\b(?=\\w)') // the start of a word
        atStart = false
      } else if (next === '>') {
        out.push('\\b(?<=\\w)') // the end of a word
        atStart = false
      } else {
        out.push(`\\${next}`)
        atStart = false
      }
      continue
    }
    i++
    if (SWAPPED.includes(ch)) {
      out.push(`\\${ch}`)
      atStart = false
    } else if (ch === '*' && atStart) {
      out.push('\\*')
      atStart = false
    } else if (ch === '^') {
      // An anchor leaves the position a start: `^*` is a literal `*`.
      out.push(atStart ? '^' : '\\^')
    } else if (ch === '$') {
      const rest = pattern.slice(i)
      const ends = rest === '' || rest.startsWith('\\)') || rest.startsWith('\\|')
      out.push(ends ? '$' : '\\$')
      atStart = false
    } else {
      out.push(ch)
      atStart = false
    }
  }
  return out.join('')
}

/** Copy the bracket expression at `start` into `out`, with its
 *  BRE backslashes made literal; return the position after it. An
 *  unterminated bracket is copied as far as it goes, for `RegExp` to
 *  refuse in its own words. */
function bracket(pattern: string, start: number, out: string[], extended: boolean): number {
  const n = pattern.length
  out.push('[')
  let i = start + 1
  if (i < n && pattern[i] === '^') {
    out.push('^')
    i++
  }
  if (i < n && pattern[i] === ']') {
    out.push('\\]')
    i++
  }
  while (i < n) {
    const ch = pattern[i] as string
    if (ch === '[') {
      const named = /^\[:([a-zA-Z]+):\]/.exec(pattern.slice(i))
      if (named) {
        const name = named[1] as string
        const range = classes.get(name)
        if (!range) throw new SyntaxError(`invalid character class: ${name}`)
        out.push(range)
        i += named[0].length
        continue
      }
    }
    if (extended && ch === '\\') {
      out.push(pattern.slice(i, i + 2))
      i += 2
      continue
    }
    i++
    if (ch === ']') {
      out.push(']')
      return i
    }
    out.push(ch === '\\' ? '\\\\' : ch)
  }
  return i
}
