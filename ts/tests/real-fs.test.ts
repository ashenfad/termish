import { promises as fsp } from 'node:fs'
import { tmpdir } from 'node:os'
import * as nodePath from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { RealFS } from '../src/fs/real'
import { runFsConformance } from './fs-conformance'

const tempRoots: string[] = []

async function makeRoot(): Promise<string> {
  const root = await fsp.mkdtemp(nodePath.join(tmpdir(), 'realfs-'))
  tempRoots.push(root)
  return root
}

afterEach(async () => {
  while (tempRoots.length > 0) {
    const r = tempRoots.pop() as string
    await fsp.rm(r, { recursive: true, force: true })
  }
})

runFsConformance('RealFS', async () => {
  const root = await makeRoot()
  return new RealFS({ root })
})

describe('RealFS — sandbox semantics', () => {
  it('rejects relative root paths', () => {
    expect(() => new RealFS({ root: 'relative/path' })).toThrow()
  })

  it('virtual paths cannot escape the root via ..', async () => {
    const root = await makeRoot()
    await fsp.writeFile(nodePath.join(root, 'inside.txt'), 'in')
    const outside = nodePath.join(root, '..', 'outside.txt')
    await fsp.writeFile(outside, 'out').catch(() => {
      // already exists or permission — fine; we just need a target.
    })
    const fs = new RealFS({ root })
    // resolve() collapses `..` against `/`, so we end up at `/outside.txt`,
    // which maps to `${root}/outside.txt` — never outside `root`.
    expect(await fs.exists('/../outside.txt')).toBe(false)
    expect(await fs.exists('/inside.txt')).toBe(true)
    await fsp.rm(outside, { force: true })
  })

  it('writes hit the host filesystem', async () => {
    const root = await makeRoot()
    const fs = new RealFS({ root })
    await fs.write('/note.txt', new TextEncoder().encode('hello'))
    const real = await fsp.readFile(nodePath.join(root, 'note.txt'), 'utf8')
    expect(real).toBe('hello')
  })

  it('listDetailed paths reflect the queried prefix', async () => {
    const root = await makeRoot()
    const fs = new RealFS({ root })
    await fs.mkdir('/d', { parents: true })
    await fs.write('/d/a', new Uint8Array([1]))
    const got = await fs.listDetailed('/d')
    expect(got.find((e) => e.name === 'a')?.path).toBe('/d/a')
  })
})

describe('RealFS — walking over symbolic links', () => {
  it('does not follow ancestor links when find evaluates -prune', async () => {
    const root = await makeRoot()
    await fsp.mkdir(nodePath.join(root, 'a'))
    await fsp.writeFile(nodePath.join(root, 'a', 'file'), 'content')
    await fsp.symlink('..', nodePath.join(root, 'a', 'up'))
    const fs = new RealFS({ root })
    const { execute } = await import('../src/index')
    const cmd = 'find . -maxdepth 5 -name skip -prune -o -type f -print'
    expect(await execute(cmd, fs)).toBe('./a/file\n')
  })

  it('never descends ** through a link to a directory, but still lists the link', async () => {
    const root = await makeRoot()
    await fsp.mkdir(nodePath.join(root, 'a', 'sub'), { recursive: true })
    await fsp.writeFile(nodePath.join(root, 'a', 'sub', 'x.txt'), 'x')
    await fsp.symlink('..', nodePath.join(root, 'a', 'up')) // a loop back to the root
    const fs = new RealFS({ root })
    expect(await fs.isSymlink('/a/up')).toBe(true)
    expect(await fs.isSymlink('/a/sub')).toBe(false)
    const { execute } = await import('../src/index')
    expect((await execute('echo a/**', fs)).trim().split(' ')).toEqual([
      'a/',
      'a/sub',
      'a/sub/x.txt',
      'a/up',
    ])
    expect((await execute('echo a/**/*.txt', fs)).trim()).toBe('a/sub/x.txt')
  })
})

describe('RealFS — links leading outside the root', () => {
  async function setup(): Promise<{ fs: RealFS; root: string; outside: string }> {
    const root = await makeRoot()
    const outside = await makeRoot()
    await fsp.writeFile(nodePath.join(outside, 'secret.txt'), 'secret')
    await fsp.symlink(outside, nodePath.join(root, 'out'))
    await fsp.symlink(nodePath.join(outside, 'secret.txt'), nodePath.join(root, 'secret-link'))
    await fsp.symlink(nodePath.join(outside, 'new.txt'), nodePath.join(root, 'dangling'))
    await fsp.mkdir(nodePath.join(root, 'in'))
    await fsp.writeFile(nodePath.join(root, 'in', 'ok.txt'), 'ok')
    await fsp.symlink('in', nodePath.join(root, 'in-link'))
    await fsp.symlink(nodePath.join('in', 'ok.txt'), nodePath.join(root, 'ok-link'))
    return { fs: new RealFS({ root }), root, outside }
  }

  it('refuses reads, stats and listings through them with EACCES', async () => {
    const { fs } = await setup()
    await expect(fs.read('/out/secret.txt')).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.read('/secret-link')).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.stat('/out/secret.txt')).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.list('/out')).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.chdir('/out')).rejects.toMatchObject({ code: 'EACCES' })
    expect(await fs.exists('/out/secret.txt')).toBe(false)
    expect(await fs.isDir('/out')).toBe(false)
  })

  it('refuses writes through them, a dangling link included', async () => {
    const { fs, outside } = await setup()
    const y = new TextEncoder().encode('y')
    await expect(fs.write('/out/secret.txt', y)).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.write('/out/new.txt', y)).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.write('/dangling', y)).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.mkdir('/out/d', { parents: true })).rejects.toMatchObject({ code: 'EACCES' })
    expect(await fsp.readFile(nodePath.join(outside, 'secret.txt'), 'utf8')).toBe('secret')
    await expect(fsp.stat(nodePath.join(outside, 'new.txt'))).rejects.toThrow()
    await expect(fsp.stat(nodePath.join(outside, 'd'))).rejects.toThrow()
  })

  it('removes and renames a link itself, never its target', async () => {
    const { fs, root, outside } = await setup()
    expect(await fs.isSymlink('/secret-link')).toBe(true)
    await fs.rename('/secret-link', '/moved-link')
    expect((await fsp.lstat(nodePath.join(root, 'moved-link'))).isSymbolicLink()).toBe(true)
    await fs.remove('/moved-link')
    await fs.remove('/out')
    expect(await fsp.readFile(nodePath.join(outside, 'secret.txt'), 'utf8')).toBe('secret')
    expect(await fs.exists('/out')).toBe(false)
  })

  it('lists a link that leads out as itself, without its target', async () => {
    const { fs } = await setup()
    const got = await fs.listDetailed('/')
    const out = got.find((e) => e.name === 'out')
    expect(out?.isDir).toBe(false)
    const okLink = got.find((e) => e.name === 'ok-link')
    expect(okLink?.size).toBe(2)
    expect(got.find((e) => e.name === 'in-link')?.isDir).toBe(true)
  })

  it('follows links that stay inside', async () => {
    const { fs } = await setup()
    expect(new TextDecoder().decode(await fs.read('/ok-link'))).toBe('ok')
    expect(new TextDecoder().decode(await fs.read('/in-link/ok.txt'))).toBe('ok')
    await fs.write('/in-link/new.txt', new TextEncoder().encode('n'))
    expect(await fs.isFile('/in/new.txt')).toBe(true)
    expect(await fs.list('/in-link')).toEqual(['new.txt', 'ok.txt'])
  })

  it('refuses a link that leaves and comes back through ..', async () => {
    const { fs, root } = await setup()
    // `out/..` is the outside directory's parent, not the root.
    await fsp.symlink(`out${nodePath.sep}..`, nodePath.join(root, 'up'))
    await expect(fs.list('/up')).rejects.toMatchObject({ code: 'EACCES' })
  })

  it('refuses a link that climbs out of a missing directory to another link', async () => {
    const { fs, root, outside } = await setup()
    await fsp.symlink(`missing${nodePath.sep}..${nodePath.sep}out`, nodePath.join(root, 'escape'))
    const y = new TextEncoder().encode('y')
    await expect(fs.read('/escape/secret.txt')).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.write('/escape/new.txt', y)).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fs.mkdir('/escape/d', { parents: true })).rejects.toMatchObject({
      code: 'EACCES',
    })
    await expect(fs.list('/escape')).rejects.toMatchObject({ code: 'EACCES' })
    await expect(fsp.stat(nodePath.join(outside, 'new.txt'))).rejects.toThrow()
    await expect(fsp.stat(nodePath.join(outside, 'd'))).rejects.toThrow()
  })

  it('never makes a directory where a dangling link points', async () => {
    const { fs, root } = await setup()
    await fsp.symlink('in/missing', nodePath.join(root, 'inner-dangling'))
    await expect(fs.mkdir('/inner-dangling')).rejects.toMatchObject({ code: 'EEXIST' })
    await expect(
      fs.mkdir('/inner-dangling', { parents: true, existOk: true }),
    ).rejects.toMatchObject({ code: 'EEXIST' })
    await expect(fs.mkdir('/inner-dangling/b', { parents: true })).rejects.toMatchObject({
      code: 'ENOENT',
    })
    await expect(fsp.lstat(nodePath.join(root, 'in', 'missing'))).rejects.toThrow()
    expect((await fsp.lstat(nodePath.join(root, 'inner-dangling'))).isSymbolicLink()).toBe(true)
  })

  it('gives up on a link loop', async () => {
    const { fs, root } = await setup()
    await fsp.symlink('loop-b', nodePath.join(root, 'loop-a'))
    await fsp.symlink('loop-a', nodePath.join(root, 'loop-b'))
    await expect(fs.read('/loop-a')).rejects.toMatchObject({ code: 'EINVAL' })
  })
})

describe('RealFS — the filesystem root as the root', () => {
  it('reaches paths below /', async () => {
    const dir = await fsp.realpath(await makeRoot())
    await fsp.writeFile(nodePath.join(dir, 'f.txt'), 'hi')
    const fs = new RealFS({ root: nodePath.parse(dir).root })
    const virtual = dir
      .split(nodePath.sep)
      .join('/')
      .replace(/^[A-Za-z]:/, '')
    expect(await fs.isDir(virtual)).toBe(true)
    expect(new TextDecoder().decode(await fs.read(`${virtual}/f.txt`))).toBe('hi')
    expect(await fs.list(virtual)).toEqual(['f.txt'])
  })
})
