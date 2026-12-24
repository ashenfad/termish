import { describe, expect, it } from 'vitest'
import { TerminalError } from '../src/errors'
import { MemoryFS } from '../src/fs/memory'
import { execute } from '../src/interpreter'

const enc = new TextEncoder()
const bytes = (s: string): Uint8Array => enc.encode(s)

/** The output of a diff that finds a difference: exit 1, in silence. */
async function differing(script: string, fs: MemoryFS): Promise<string> {
  const e = await execute(script, fs).catch((e: unknown) => e)
  if (!(e instanceof TerminalError)) throw new Error(`${script} should exit 1`)
  expect(e.exitCode).toBe(1)
  expect(e.displayStderr).toBe('')
  return e.partialOutput
}

describe('diff — basics', () => {
  it('produces no output when files are identical', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('one\ntwo\nthree\n'))
    await fs.write('/b', bytes('one\ntwo\nthree\n'))
    expect(await execute('diff /a /b', fs)).toBe('')
  })

  it('emits unified diff for differing files', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('one\ntwo\nthree\n'))
    await fs.write('/b', bytes('one\nTWO\nthree\n'))
    const out = await differing('diff /a /b', fs)
    expect(out.startsWith('--- /a\n+++ /b\n')).toBe(true)
    expect(out.includes('@@')).toBe(true)
    expect(out.includes('-two\n')).toBe(true)
    expect(out.includes('+TWO\n')).toBe(true)
  })

  it('handles pure insertions', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('one\ntwo\n'))
    await fs.write('/b', bytes('one\ntwo\nthree\n'))
    const out = await differing('diff /a /b', fs)
    expect(out.includes('+three\n')).toBe(true)
    // No deletion lines (a `-` prefix that isn't the `---` file header).
    const hasDeletion = out
      .split('\n')
      .some((line) => line.startsWith('-') && !line.startsWith('---'))
    expect(hasDeletion).toBe(false)
  })

  it('handles pure deletions', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('one\ntwo\nthree\n'))
    await fs.write('/b', bytes('one\nthree\n'))
    const out = await differing('diff /a /b', fs)
    expect(out.includes('-two\n')).toBe(true)
    const hasInsertion = out
      .split('\n')
      .some((line) => line.startsWith('+') && !line.startsWith('+++'))
    expect(hasInsertion).toBe(false)
  })
})

describe('diff — flags', () => {
  it('-q (brief) just reports difference', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('A\n'))
    await fs.write('/b', bytes('B\n'))
    const out = await differing('diff -q /a /b', fs)
    expect(out).toBe('Files /a and /b differ\n')
  })

  it('-q is silent on identical files', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('same\n'))
    await fs.write('/b', bytes('same\n'))
    expect(await execute('diff -q /a /b', fs)).toBe('')
  })

  it('-i ignores case differences', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('Hello\nWorld\n'))
    await fs.write('/b', bytes('hello\nworld\n'))
    expect(await execute('diff -i /a /b', fs)).toBe('')
  })

  it('-w ignores all whitespace differences', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('hello world\n'))
    await fs.write('/b', bytes('hello    world\n'))
    expect(await execute('diff -w /a /b', fs)).toBe('')
  })

  it('-b ignores changes in amount of whitespace', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('a  b  c\n'))
    await fs.write('/b', bytes('a b c\n'))
    expect(await execute('diff -b /a /b', fs)).toBe('')
  })

  it('-B ignores blank-line changes', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('one\n\ntwo\n'))
    await fs.write('/b', bytes('one\ntwo\n'))
    expect(await execute('diff -B /a /b', fs)).toBe('')
  })

  it('-U N changes context line count', async () => {
    const fs = new MemoryFS()
    const a = ['a', 'b', 'c', 'd', 'e', 'f', 'g'].map((s) => `${s}\n`).join('')
    const b = ['a', 'b', 'c', 'X', 'e', 'f', 'g'].map((s) => `${s}\n`).join('')
    await fs.write('/a', bytes(a))
    await fs.write('/b', bytes(b))
    const out = await differing('diff -U 1 /a /b', fs)
    // With 1 line of context, hunk should include c, -d, +X, e (4 lines total)
    expect(out.includes(' c\n')).toBe(true)
    expect(out.includes('-d\n')).toBe(true)
    expect(out.includes('+X\n')).toBe(true)
    expect(out.includes(' e\n')).toBe(true)
    expect(out.includes(' b\n')).toBe(false) // outside context
  })

  it('-c context format uses *** / --- markers', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('one\ntwo\nthree\n'))
    await fs.write('/b', bytes('one\nTWO\nthree\n'))
    const out = await differing('diff -c /a /b', fs)
    expect(out.startsWith('*** /a\n--- /b\n')).toBe(true)
    expect(out.includes('***************\n')).toBe(true)
  })
})

describe('diff — recursive directory diff', () => {
  it('-r diffs files present in both, calls out unique files', async () => {
    const fs = new MemoryFS()
    await fs.mkdir('/a/sub', { parents: true })
    await fs.mkdir('/b/sub', { parents: true })
    await fs.write('/a/common.txt', bytes('hello\n'))
    await fs.write('/b/common.txt', bytes('hello modified\n'))
    await fs.write('/a/only-a.txt', bytes('a\n'))
    await fs.write('/b/only-b.txt', bytes('b\n'))
    await fs.write('/a/sub/inside.txt', bytes('inside\n'))
    await fs.write('/b/sub/inside.txt', bytes('inside\n'))

    const out = await differing('diff -r /a /b', fs)
    expect(out.includes('Only in /a: only-a.txt')).toBe(true)
    expect(out.includes('Only in /b: only-b.txt')).toBe(true)
    expect(out.includes('--- /a/common.txt')).toBe(true)
    expect(out.includes('hello modified')).toBe(true)
    // Identical sub/inside.txt produces no output
    expect(out.includes('sub/inside.txt')).toBe(false)
  })
})

describe('diff — bytes that are not UTF-8', () => {
  it('tells apart files that are shown alike', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', new Uint8Array([0xff, 0x0a]))
    await fs.write('/b', new Uint8Array([0xfe, 0x0a]))
    await fs.write('/c', new Uint8Array([0xff, 0x0a]))
    expect(await differing('diff -q /a /b', fs)).toBe('Files /a and /b differ\n')
    const shown = await differing('diff /a /b', fs)
    expect(shown.endsWith('@@ -1 +1 @@\n-\ufffd\n+\ufffd\n')).toBe(true)
    expect(await execute('diff /a /c', fs)).toBe('')
  })

  // Truncated, overlong, a surrogate, past U+10FFFF, stray continuation:
  // each beside valid text of every length, which -i still folds.
  it.each([
    ['truncated', [0xe2, 0x82], [0xe2, 0x83]],
    ['overlong', [0xe0, 0x80, 0x80], [0xe0, 0x80, 0x81]],
    ['surrogate', [0xed, 0xa0, 0x80], [0xed, 0xa0, 0x81]],
    ['too large', [0xf4, 0x90, 0x80, 0x80], [0xf4, 0x90, 0x80, 0x81]],
    ['continuation', [0x80], [0x81]],
  ])('keeps %s bytes distinct under -i', async (_, one, other) => {
    const fs = new MemoryFS()
    const line = (text: string, raw: number[]) =>
      new Uint8Array([...bytes(text), ...raw, ...bytes(`${text}\n`)])
    await fs.write('/a', line('Aé€😀', one))
    await fs.write('/b', line('aÉ€😀', other))
    await fs.write('/c', line('aÉ€😀', one))
    expect(await differing('diff -qi /a /b', fs)).toBe('Files /a and /b differ\n')
    expect(await execute('diff -i /a /c', fs)).toBe('')
  })
})

describe('diff — errors', () => {
  it('errors with fewer than two files', async () => {
    await expect(execute('diff /one', new MemoryFS())).rejects.toBeInstanceOf(TerminalError)
  })

  it('errors when one file is missing', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes(''))
    await expect(execute('diff /a /missing', fs)).rejects.toMatchObject({ exitCode: 2 })
  })

  it('exits 2, not 1, for a file it cannot read', async () => {
    const fs = new MemoryFS()
    await fs.write('/a', bytes('x\n'))
    fs.read = async () => {
      throw new Error('Permission denied')
    }
    await expect(execute('diff /a /a', fs)).rejects.toMatchObject({
      exitCode: 2,
      message: 'diff: /a: Permission denied',
    })
  })

  it('-r exits 2 for directories it cannot list, not 0', async () => {
    const fs = new MemoryFS()
    await fs.mkdir('/l')
    await fs.mkdir('/r')
    fs.listDetailed = async () => {
      throw new Error('Permission denied')
    }
    await expect(execute('diff -r /l /r', fs)).rejects.toMatchObject({ exitCode: 2 })
  })
})
