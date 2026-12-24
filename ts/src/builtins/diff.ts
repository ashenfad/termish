/**
 * `diff` — line-by-line file comparison.
 *
 * Direct port of termish-py's `diff.py`. The hard part — Python's
 * `difflib.unified_diff` / `difflib.context_diff` — gets a hand-rolled
 * LCS-based replacement here (no external deps).
 *
 * Algorithm:
 *   1. Read both files, split into lines (terminators preserved).
 *   2. Compute an LCS-backed edit script: a sequence of
 *      `equal | insert | delete` operations.
 *   3. Group ops into hunks bounded by `N` lines of context around
 *      each non-equal run.
 *   4. Format as unified diff (default) or context diff (`-c`).
 *
 * Exits as GNU diff does: 0 when the inputs match, 1 when they differ,
 * 2 for trouble. A difference is reported on stdout alone, so exit 1 is
 * silent, as grep's is when nothing matches.
 *
 * For typical file sizes (hundreds of lines) the LCS DP is fine —
 * O(mn) time and space. Switch to Myers' O(ND) if a real consumer
 * starts diffing megabytes.
 */

import type { CommandContext, CommandHandler } from '../context'
import { TerminalError } from '../errors'
import { describeFsError } from '../fs/errors'
import type { FileInfo, FileSystem } from '../fs/protocol'
import { parseArgs } from './_argparse'

// A leading byte order mark is kept: it is a difference like any other.
const decoder = new TextDecoder('utf-8', { fatal: false, ignoreBOM: true })
const strictDecoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true })

const SAME = 0
const DIFFERENT = 1
const TROUBLE = 2
type Status = typeof SAME | typeof DIFFERENT | typeof TROUBLE

interface DiffOptions {
  brief: boolean
  context: boolean // -c context format (old style)
  unifiedContext: number // N lines around each hunk
  ignoreBlankLines: boolean
  ignoreAllSpace: boolean
  ignoreSpaceChange: boolean
  ignoreCase: boolean
}

export const diff: CommandHandler = async (ctx) => {
  let status: Status
  try {
    status = await run(ctx)
  } catch (e) {
    // Any failure is trouble: exit 1 would say the files differ.
    const message = e instanceof TerminalError ? e.message : `diff: ${describeError(e)}`
    throw new TerminalError(message, { exitCode: TROUBLE })
  }
  return status === SAME ? undefined : { exitCode: status, stderr: '' }
}

/** Run diff; its exit status. */
async function run(ctx: CommandContext): Promise<Status> {
  const parsed = parseArgs(
    ctx.args,
    {
      flags: {
        unified: { aliases: ['-u', '--unified'] },
        unifiedContext: { aliases: ['-U', '--unified-context'], takesValue: true },
        context: { aliases: ['-c', '--context'] },
        brief: { aliases: ['-q', '--brief'] },
        ignoreBlankLines: { aliases: ['-B', '--ignore-blank-lines'] },
        ignoreAllSpace: { aliases: ['-w', '--ignore-all-space'] },
        ignoreSpaceChange: { aliases: ['-b', '--ignore-space-change'] },
        ignoreCase: { aliases: ['-i', '--ignore-case'] },
        recursive: { aliases: ['-r', '--recursive'] },
      },
      maxPositional: 2,
    },
    'diff',
  )

  if (parsed.positional.length < 2) {
    throw new TerminalError('diff: requires two file arguments (e.g., diff file1.txt file2.txt)')
  }
  const [file1, file2] = parsed.positional as [string, string]

  const opts: DiffOptions = {
    brief: parsed.flags.brief === true,
    context: parsed.flags.context === true,
    unifiedContext: numericFlag(parsed.flags.unifiedContext, 3),
    ignoreBlankLines: parsed.flags.ignoreBlankLines === true,
    ignoreAllSpace: parsed.flags.ignoreAllSpace === true,
    ignoreSpaceChange: parsed.flags.ignoreSpaceChange === true,
    ignoreCase: parsed.flags.ignoreCase === true,
  }

  if (
    parsed.flags.recursive === true &&
    (await ctx.fs.isDir(file1)) &&
    (await ctx.fs.isDir(file2))
  ) {
    return diffRecursive(file1, file2, opts, ctx.fs, ctx.stdout)
  }

  return diffPair(file1, file2, opts, ctx.fs, ctx.stdout)
}

// ---------------------------------------------------------------------------
// Single-file pair
// ---------------------------------------------------------------------------

/** Diff two files, writing the output; the exit status. */
async function diffPair(
  path1: string,
  path2: string,
  opts: DiffOptions,
  fs: FileSystem,
  stdout: { write: (s: string) => void },
): Promise<Status> {
  const file1Bytes = await readFile(path1, fs)
  const file2Bytes = await readFile(path2, fs)
  if (sameItems(file1Bytes, file2Bytes)) return SAME

  const file1Lines = splitLinesKeepEnds(decodeDistinct(file1Bytes))
  const file2Lines = splitLinesKeepEnds(decodeDistinct(file2Bytes))

  const needsPreprocess =
    opts.ignoreBlankLines || opts.ignoreAllSpace || opts.ignoreSpaceChange || opts.ignoreCase

  const cmp1 = needsPreprocess ? preprocess(file1Lines, opts) : file1Lines
  const cmp2 = needsPreprocess ? preprocess(file2Lines, opts) : file2Lines

  if (sameItems(cmp1, cmp2)) return SAME

  if (opts.brief) {
    stdout.write(`Files ${path1} and ${path2} differ\n`)
    return DIFFERENT
  }

  const ops = computeEditScript(cmp1, cmp2)
  const hunks = groupIntoHunks(ops, opts.unifiedContext)

  // What is shown is the files' own lines, not what they were compared
  // as: preprocessing and the bytes kept distinct are undone. Those bytes
  // never hold a line end, so both decodings split into the same lines.
  const displayCmp1 = splitLinesKeepEnds(decoder.decode(file1Bytes))
  const displayCmp2 = splitLinesKeepEnds(decoder.decode(file2Bytes))

  if (opts.context) {
    formatContextDiff(hunks, ops, displayCmp1, displayCmp2, path1, path2, stdout)
  } else {
    formatUnifiedDiff(hunks, ops, displayCmp1, displayCmp2, path1, path2, stdout)
  }
  return DIFFERENT
}

async function readFile(path: string, fs: FileSystem): Promise<Uint8Array> {
  try {
    return await fs.read(path)
  } catch (e) {
    throw new TerminalError(`diff: ${path}: ${describeError(e)}`)
  }
}

function preprocess(lines: readonly string[], opts: DiffOptions): string[] {
  let out = [...lines]
  if (opts.ignoreBlankLines) {
    out = out.filter((line) => line.trim().length > 0)
  }
  if (opts.ignoreAllSpace) {
    out = out.map((line) => line.replace(/[ \t\r\f\v]+/g, ''))
  } else if (opts.ignoreSpaceChange) {
    out = out.map((line) => {
      const hasNl = line.endsWith('\n')
      const stripped = line.replace(/[ \t]+/g, ' ').trimEnd()
      return hasNl ? `${stripped}\n` : stripped
    })
  }
  if (opts.ignoreCase) {
    out = out.map((line) => line.toLowerCase())
  }
  return out
}

// ---------------------------------------------------------------------------
// Recursive directory diff
// ---------------------------------------------------------------------------

/** Diff two directories; the worst exit status of any file. */
async function diffRecursive(
  dir1: string,
  dir2: string,
  opts: DiffOptions,
  fs: FileSystem,
  stdout: { write: (s: string) => void },
): Promise<Status> {
  const d1 = dir1.replace(/\/$/, '')
  const d2 = dir2.replace(/\/$/, '')
  const files1 = await collectFilesRel(fs, d1)
  const files2 = await collectFilesRel(fs, d2)

  let status: Status = SAME
  const all = new Set<string>([...files1, ...files2])
  for (const rel of [...all].sort()) {
    const p1 = `${d1}/${rel}`
    const p2 = `${d2}/${rel}`
    let found: Status = DIFFERENT
    if (!files1.has(rel)) {
      stdout.write(`Only in ${d2}: ${rel}\n`)
    } else if (!files2.has(rel)) {
      stdout.write(`Only in ${d1}: ${rel}\n`)
    } else {
      found = await diffPair(p1, p2, opts, fs, stdout)
    }
    if (found > status) status = found
  }
  return status
}

async function collectFilesRel(fs: FileSystem, root: string): Promise<Set<string>> {
  const result = new Set<string>()
  let items: FileInfo[]
  try {
    items = await fs.listDetailed(root, { recursive: true })
  } catch (e) {
    // Read as empty, a directory that can't be listed could match.
    throw new TerminalError(`diff: ${root}: ${describeError(e)}`)
  }
  const stripped = root === '/' ? '' : root.replace(/\/$/, '')
  for (const item of items) {
    if (!item.isDir) {
      let rel = item.path
      if (rel.startsWith(`${stripped}/`)) rel = rel.slice(stripped.length + 1)
      result.add(rel)
    }
  }
  return result
}

// ---------------------------------------------------------------------------
// Edit script computation
// ---------------------------------------------------------------------------

interface EditOp {
  type: 'equal' | 'insert' | 'delete'
  /** Index into the original `a` array (for `equal` and `delete`). */
  i?: number
  /** Index into the original `b` array (for `equal` and `insert`). */
  j?: number
}

/**
 * Compute an LCS-backed edit script: the sequence of `equal`,
 * `insert`, `delete` ops that transforms `a` into `b`.
 *
 * Uses dynamic programming over the LCS table — O(mn) time and space.
 */
function computeEditScript(a: readonly string[], b: readonly string[]): EditOp[] {
  const m = a.length
  const n = b.length

  // dp[i][j] = length of LCS of a[0..i-1] and b[0..j-1]
  const dp: number[][] = []
  for (let i = 0; i <= m; i++) dp.push(new Array(n + 1).fill(0))
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      if (a[i - 1] === b[j - 1]) {
        ;(dp[i] as number[])[j] = ((dp[i - 1] as number[])[j - 1] as number) + 1
      } else {
        ;(dp[i] as number[])[j] = Math.max(
          (dp[i - 1] as number[])[j] as number,
          (dp[i] as number[])[j - 1] as number,
        )
      }
    }
  }

  // Backtrack from (m, n) to (0, 0) collecting ops.
  const ops: EditOp[] = []
  let i = m
  let j = n
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && a[i - 1] === b[j - 1]) {
      ops.push({ type: 'equal', i: i - 1, j: j - 1 })
      i--
      j--
    } else if (
      j > 0 &&
      (i === 0 || ((dp[i] as number[])[j - 1] as number) >= ((dp[i - 1] as number[])[j] as number))
    ) {
      ops.push({ type: 'insert', j: j - 1 })
      j--
    } else {
      ops.push({ type: 'delete', i: i - 1 })
      i--
    }
  }
  ops.reverse()
  return ops
}

// ---------------------------------------------------------------------------
// Hunk grouping
// ---------------------------------------------------------------------------

interface Hunk {
  /** First op index in this hunk. */
  startOp: number
  /** Last op index (inclusive). */
  endOp: number
  /** Source-side start line (0-based). */
  aStart: number
  /** Source-side line count. */
  aCount: number
  /** Target-side start line (0-based). */
  bStart: number
  /** Target-side line count. */
  bCount: number
}

function groupIntoHunks(ops: readonly EditOp[], contextN: number): Hunk[] {
  // Find op-index ranges for each non-equal "change cluster" with
  // up to contextN equal ops on either side. Adjacent clusters that
  // overlap (their context boundaries touch) are merged.
  const hunks: Hunk[] = []
  const n = ops.length
  let i = 0
  while (i < n) {
    if (ops[i]?.type === 'equal') {
      i++
      continue
    }
    // Found a change. Walk back up to contextN equals.
    let start = i
    let backCtx = 0
    while (start > 0 && ops[start - 1]?.type === 'equal' && backCtx < contextN) {
      start--
      backCtx++
    }
    // Walk forward through changes + interior equals (up to 2*contextN
    // equals between two changes still merge into one hunk).
    let end = i
    while (end < n) {
      if (ops[end]?.type !== 'equal') {
        end++
        continue
      }
      // Consecutive equals — count and decide whether to break.
      let runEnd = end
      while (runEnd < n && ops[runEnd]?.type === 'equal') runEnd++
      const runLen = runEnd - end
      const hasMoreChanges = runEnd < n
      if (hasMoreChanges && runLen <= 2 * contextN) {
        end = runEnd
        continue
      }
      // Take up to contextN trailing equals as context, stop.
      const take = Math.min(contextN, runLen)
      end = end + take
      break
    }
    if (end > n) end = n

    // Compute aStart/aCount/bStart/bCount from the ops slice.
    let aStart = -1
    let bStart = -1
    let aCount = 0
    let bCount = 0
    for (let k = start; k < end; k++) {
      const op = ops[k] as EditOp
      if (op.type === 'equal') {
        if (aStart < 0 && op.i !== undefined) aStart = op.i
        if (bStart < 0 && op.j !== undefined) bStart = op.j
        aCount++
        bCount++
      } else if (op.type === 'delete') {
        if (aStart < 0 && op.i !== undefined) aStart = op.i
        aCount++
      } else {
        if (bStart < 0 && op.j !== undefined) bStart = op.j
        bCount++
      }
    }

    hunks.push({
      startOp: start,
      endOp: end - 1,
      aStart: Math.max(0, aStart),
      aCount,
      bStart: Math.max(0, bStart),
      bCount,
    })
    i = end
  }
  return hunks
}

// ---------------------------------------------------------------------------
// Output formatting
// ---------------------------------------------------------------------------

function formatUnifiedDiff(
  hunks: readonly Hunk[],
  ops: readonly EditOp[],
  a: readonly string[],
  b: readonly string[],
  pathA: string,
  pathB: string,
  stdout: { write: (s: string) => void },
): void {
  if (hunks.length === 0) return
  stdout.write(`--- ${pathA}\n`)
  stdout.write(`+++ ${pathB}\n`)
  for (const h of hunks) {
    // Unified hunk header: 1-based line numbers, count omitted if 1.
    const aHdr = h.aCount === 1 ? `${h.aStart + 1}` : `${h.aStart + 1},${h.aCount}`
    const bHdr = h.bCount === 1 ? `${h.bStart + 1}` : `${h.bStart + 1},${h.bCount}`
    stdout.write(`@@ -${aHdr} +${bHdr} @@\n`)
    for (let k = h.startOp; k <= h.endOp; k++) {
      const op = ops[k] as EditOp
      const line =
        op.type === 'insert' ? (b[op.j as number] as string) : (a[op.i as number] as string)
      const prefix = op.type === 'equal' ? ' ' : op.type === 'insert' ? '+' : '-'
      stdout.write(`${prefix}${ensureNewline(line)}`)
    }
  }
}

function formatContextDiff(
  hunks: readonly Hunk[],
  ops: readonly EditOp[],
  a: readonly string[],
  b: readonly string[],
  pathA: string,
  pathB: string,
  stdout: { write: (s: string) => void },
): void {
  if (hunks.length === 0) return
  stdout.write(`*** ${pathA}\n`)
  stdout.write(`--- ${pathB}\n`)
  for (const h of hunks) {
    // A run of changes that both deletes and inserts is a change, marked
    // `!` on both sides; a run that only deletes is `-`, only inserts `+`.
    const mark = new Map<number, string>()
    let k = h.startOp
    while (k <= h.endOp) {
      if ((ops[k] as EditOp).type === 'equal') {
        k++
        continue
      }
      let end = k
      while (end + 1 <= h.endOp && (ops[end + 1] as EditOp).type !== 'equal') end++
      const run = ops.slice(k, end + 1)
      const changed = run.some((o) => o.type === 'delete') && run.some((o) => o.type === 'insert')
      for (let r = k; r <= end; r++) {
        mark.set(r, changed ? '! ' : (ops[r] as EditOp).type === 'delete' ? '- ' : '+ ')
      }
      k = end + 1
    }
    const ofHunk = ops.slice(h.startOp, h.endOp + 1)
    stdout.write('***************\n')
    // A side with nothing removed (or nothing added) shows only its range.
    stdout.write(`*** ${contextRange(h.aStart, h.aCount)} ****\n`)
    if (ofHunk.some((o) => o.type === 'delete')) {
      for (let r = h.startOp; r <= h.endOp; r++) {
        const op = ops[r] as EditOp
        if (op.type === 'insert') continue
        stdout.write(`${mark.get(r) ?? '  '}${ensureNewline(a[op.i as number] as string)}`)
      }
    }
    stdout.write(`--- ${contextRange(h.bStart, h.bCount)} ----\n`)
    if (ofHunk.some((o) => o.type === 'insert')) {
      for (let r = h.startOp; r <= h.endOp; r++) {
        const op = ops[r] as EditOp
        if (op.type === 'delete') continue
        stdout.write(`${mark.get(r) ?? '  '}${ensureNewline(b[op.j as number] as string)}`)
      }
    }
  }
}

/** A context diff's range: `first,last`, one number for a single line,
 *  and the line before for an empty range. */
function contextRange(start: number, count: number): string {
  const first = count === 0 ? start : start + 1
  return count <= 1 ? `${first}` : `${first},${first + count - 1}`
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Decode UTF-8 with each byte that isn't part of a valid sequence as a
 *  lone surrogate of its own (0xDC00 + the byte), as Python's
 *  `surrogateescape` does. U+FFFD would make all such bytes alike, and
 *  files that differ in them the same. For comparing, never for output. */
function decodeDistinct(bytes: Uint8Array): string {
  try {
    return strictDecoder.decode(bytes)
  } catch {
    // Not all UTF-8: pick out the bytes that aren't.
  }
  const parts: string[] = []
  let validFrom = 0
  let i = 0
  while (i < bytes.length) {
    const length = sequenceLength(bytes, i)
    if (length > 0) {
      i += length
      continue
    }
    if (i > validFrom) parts.push(strictDecoder.decode(bytes.subarray(validFrom, i)))
    parts.push(String.fromCharCode(0xdc00 + (bytes[i] as number)))
    i++
    validFrom = i
  }
  parts.push(strictDecoder.decode(bytes.subarray(validFrom)))
  return parts.join('')
}

/** The length of the valid UTF-8 sequence at `at`, or 0 for none. */
function sequenceLength(bytes: Uint8Array, at: number): number {
  const lead = bytes[at] as number
  if (lead < 0x80) return 1
  const length = lead < 0xc2 ? 0 : lead < 0xe0 ? 2 : lead < 0xf0 ? 3 : lead < 0xf5 ? 4 : 0
  if (length === 0 || at + length > bytes.length) return 0
  // The second byte's range is narrower after some leads: no overlong
  // forms, no surrogates, nothing past U+10FFFF.
  const second = bytes[at + 1] as number
  const low = lead === 0xe0 ? 0xa0 : lead === 0xf0 ? 0x90 : 0x80
  const high = lead === 0xed ? 0x9f : lead === 0xf4 ? 0x8f : 0xbf
  if (second < low || second > high) return 0
  for (let k = 2; k < length; k++) {
    if (((bytes[at + k] as number) & 0xc0) !== 0x80) return 0
  }
  return length
}

function splitLinesKeepEnds(text: string): string[] {
  if (text.length === 0) return []
  const lines: string[] = []
  let i = 0
  let lineStart = 0
  while (i < text.length) {
    const c = text[i] as string
    if (c === '\n') {
      lines.push(text.slice(lineStart, i + 1))
      i++
      lineStart = i
    } else if (c === '\r') {
      const end = text[i + 1] === '\n' ? i + 2 : i + 1
      lines.push(text.slice(lineStart, end))
      i = end
      lineStart = end
    } else {
      i++
    }
  }
  if (lineStart < text.length) lines.push(text.slice(lineStart))
  return lines
}

function ensureNewline(line: string): string {
  return line.endsWith('\n') ? line : `${line}\n`
}

function sameItems<T>(a: ArrayLike<T>, b: ArrayLike<T>): boolean {
  if (a.length !== b.length) return false
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false
  return true
}

function numericFlag(raw: string | boolean | string[] | undefined, fallback: number): number {
  if (typeof raw !== 'string') return fallback
  const n = Number.parseInt(raw, 10)
  return Number.isNaN(n) ? fallback : n
}

function describeError(e: unknown): string {
  return describeFsError(e)
}
