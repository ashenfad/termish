/**
 * `RealFS` — Node.js-backed `FileSystem` rooted at a host directory.
 *
 * Every virtual POSIX path (`/data/file.txt`) maps to a real path under
 * the configured `root` (`${root}/data/file.txt`). The root acts as
 * the FS's virtual `/`, so agent code that operates on `/foo` cannot
 * reach anything outside the sandbox.
 *
 * Symbolic links are followed one component at a time, and a path whose
 * resolved location falls outside the root's real location is refused
 * with `EACCES`: a link inside the root that points at `/etc` can't be
 * read, written or listed through. Links that stay inside work as
 * usual. The check sees the links present when a call starts; it can't
 * stop another process swapping a directory for a link mid-call.
 *
 * The root is a host path in the platform's own syntax (`C:\work` on
 * Windows); virtual paths are always POSIX.
 *
 * Designed for Node only — the implementation imports `node:fs/promises`.
 * For browser-side real-FS access, use the File System Access API in a
 * separate adapter (not implemented here).
 */

import { promises as fsp } from 'node:fs'
import type { Stats } from 'node:fs'
import * as hostPath from 'node:path'
import { FsError, missingParent } from './errors'
import { dirname, joinPath, resolve } from './path'
import type { FileInfo, FileMetadata, FileSystem } from './protocol'

export interface RealFSOptions {
  /** Absolute host-side path that becomes the virtual `/`. The
   *  directory must already exist; the constructor does not create it. */
  readonly root: string
  /** Initial virtual cwd. Defaults to `/`. */
  readonly cwd?: string
}

/** Links followed in resolving one path before giving up, as Linux's
 *  `MAXSYMLINKS`. */
const MAX_LINK_HOPS = 40

/** What separates components of a link's target on this platform. */
const HOST_SEP = hostPath.sep === '\\' ? /[\\/]+/ : /\/+/

export class RealFS implements FileSystem {
  readonly #root: string
  #rootReal: Promise<string> | undefined
  #cwd: string

  constructor(opts: RealFSOptions) {
    if (!hostPath.isAbsolute(opts.root)) {
      throw new Error(`RealFS: root must be absolute, got: ${opts.root}`)
    }
    this.#root = hostPath.resolve(opts.root)
    this.#cwd = opts.cwd ?? '/'
  }

  // ---------- cwd ----------

  getcwd(): string {
    return this.#cwd
  }

  async chdir(path: string): Promise<void> {
    const abs = resolve(path, this.#cwd)
    const real = await this.#host(path)
    let stat: Stats
    try {
      stat = await fsp.stat(real)
    } catch {
      throw new FsError('ENOENT', path)
    }
    if (!stat.isDirectory()) throw new FsError('ENOTDIR', path)
    this.#cwd = abs
  }

  // ---------- reads ----------

  async read(path: string): Promise<Uint8Array> {
    const real = await this.#host(path)
    let stat: Stats
    try {
      stat = await fsp.stat(real)
    } catch {
      throw new FsError('ENOENT', path)
    }
    if (stat.isDirectory()) throw new FsError('EISDIR', path)
    const buf = await fsp.readFile(real)
    return new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength)
  }

  async exists(path: string): Promise<boolean> {
    return (await this.#statOrUndefined(path)) !== undefined
  }

  async isFile(path: string): Promise<boolean> {
    return (await this.#statOrUndefined(path))?.isFile() ?? false
  }

  async isDir(path: string): Promise<boolean> {
    return (await this.#statOrUndefined(path))?.isDirectory() ?? false
  }

  async isSymlink(path: string): Promise<boolean> {
    try {
      return (await fsp.lstat(await this.#host(path, false))).isSymbolicLink()
    } catch {
      return false
    }
  }

  async stat(path: string): Promise<FileMetadata> {
    const real = await this.#host(path)
    let s: Stats
    try {
      s = await fsp.stat(real)
    } catch {
      throw new FsError('ENOENT', path)
    }
    return metadata(s)
  }

  // ---------- writes ----------

  async write(path: string, content: Uint8Array, mode: 'w' | 'a' = 'w'): Promise<void> {
    const abs = resolve(path, this.#cwd)
    const real = await this.#host(path)
    // Match MemoryFS: error if parent doesn't exist (no implicit mkdir).
    if (!(await this.isDir(dirname(abs)))) throw await missingParent(dirname(abs), this)
    // Match MemoryFS: error if path is a directory.
    try {
      const s = await fsp.stat(real)
      if (s.isDirectory()) throw new FsError('EISDIR', path)
    } catch (e) {
      // Stat failure is fine — file just doesn't exist yet.
      if (e instanceof FsError) throw e
    }
    await fsp.writeFile(real, content, { flag: mode === 'a' ? 'a' : 'w' })
  }

  async mkdir(path: string, opts: { parents?: boolean; existOk?: boolean } = {}): Promise<void> {
    const abs = resolve(path, this.#cwd)
    const real = await this.#host(path)
    // mkdir(2) never creates what a dangling link names: the link itself
    // exists, and a missing directory beneath one stays missing.
    const dangling = await this.#danglingLinkOnTheWay(abs)
    if (dangling !== undefined) throw new FsError(dangling === abs ? 'EEXIST' : 'ENOENT', path)
    try {
      const s = await fsp.stat(real)
      if (s.isFile()) throw new FsError('EEXIST', path)
      if (s.isDirectory()) {
        if (opts.existOk) return
        throw new FsError('EEXIST', path)
      }
    } catch (e) {
      if (e instanceof FsError) throw e
      // Doesn't exist yet — fine, fall through.
    }
    if (!opts.parents) {
      if (!(await this.isDir(dirname(abs)))) throw await missingParent(dirname(abs), this)
    }
    await fsp.mkdir(real, { recursive: opts.parents === true })
  }

  /** Removes a file, or a link itself (never what it points at). */
  async remove(path: string): Promise<void> {
    const real = await this.#host(path, false)
    let s: Stats
    try {
      s = await fsp.lstat(real)
    } catch {
      throw new FsError('ENOENT', path)
    }
    if (s.isDirectory()) throw new FsError('EISDIR', path)
    await fsp.unlink(real)
  }

  async rmdir(path: string): Promise<void> {
    const abs = resolve(path, this.#cwd)
    if (abs === '/') throw new FsError('EINVAL', path, 'Cannot remove the root')
    const real = await this.#host(path, false)
    let s: Stats
    try {
      s = await fsp.lstat(real)
    } catch {
      throw new FsError('ENOENT', path)
    }
    if (!s.isDirectory()) throw new FsError('ENOTDIR', path)
    const entries = await fsp.readdir(real)
    if (entries.length > 0) throw new FsError('ENOTEMPTY', path)
    await fsp.rmdir(real)
  }

  /** Moves a path; a link moves as itself, as rename(2) does. */
  async rename(src: string, dst: string): Promise<void> {
    const realSrc = await this.#host(src, false)
    const realDst = await this.#host(dst, false)
    if (realSrc === realDst) return
    try {
      await fsp.lstat(realSrc)
    } catch {
      throw new FsError('ENOENT', src)
    }
    const dstParent = dirname(resolve(dst, this.#cwd))
    if (!(await this.isDir(dstParent))) throw await missingParent(dstParent, this)
    await fsp.rename(realSrc, realDst)
  }

  // ---------- iteration ----------

  async list(path = '.', opts: { recursive?: boolean } = {}): Promise<string[]> {
    const real = await this.#host(path)
    let stat: Stats
    try {
      stat = await fsp.stat(real)
    } catch {
      throw new FsError('ENOENT', path)
    }
    if (!stat.isDirectory()) throw new FsError('ENOTDIR', path)

    const out: string[] = []
    if (opts.recursive) {
      await walk(real, '', out)
    } else {
      const entries = await fsp.readdir(real)
      for (const e of entries) out.push(e)
    }
    return out.sort()
  }

  async listDetailed(path = '.', opts: { recursive?: boolean } = {}): Promise<FileInfo[]> {
    const names = await this.list(path, opts)
    const abs = resolve(path, this.#cwd)
    const userPrefix = path === '/' ? '/' : path.replace(/\/$/, '')
    const baseReal = await this.#host(path)
    const out: FileInfo[] = []
    for (const name of names) {
      // `walk` never descends a link, so only the entry itself can be
      // one; a link is described by what it points at when that's
      // inside the root, and as itself otherwise.
      let s: Stats
      try {
        s = await fsp.lstat(hostPath.join(baseReal, ...name.split('/')))
      } catch {
        continue // pruned mid-iteration
      }
      if (s.isSymbolicLink()) {
        try {
          s = await fsp.stat(await this.#host(joinPath(abs, name)))
        } catch {
          // Dangling, or pointing outside the root: keep the link's own.
        }
      }
      const last = name.includes('/') ? (name.slice(name.lastIndexOf('/') + 1) as string) : name
      out.push({
        name: last,
        path: joinPath(userPrefix, name),
        ...metadata(s),
      })
    }
    return out
  }

  // ---------- internal ----------

  /** The root's real location, links resolved, read once. */
  #realRoot(): Promise<string> {
    if (this.#rootReal === undefined) {
      this.#rootReal = fsp.realpath(this.#root).catch((e: unknown) => {
        this.#rootReal = undefined
        throw e
      })
    }
    return this.#rootReal
  }

  /**
   * Map a virtual path to the host path to operate on, following links
   * one component at a time (the last one too unless `followLast` is
   * false, for calls that act on a link itself). Throws `EACCES` when
   * the result lies outside the root's real location.
   */
  async #host(path: string, followLast = true): Promise<string> {
    const abs = resolve(path, this.#cwd)
    // `resolve()` always gives an absolute path; guard anyway in case
    // someone constructs paths by hand.
    if (!abs.startsWith('/')) {
      throw new Error(`RealFS: expected absolute path, got: ${abs}`)
    }
    const root = await this.#realRoot()
    const pending = abs.split('/').filter((s) => s !== '' && s !== '.')
    let current = root
    let hops = 0
    while (pending.length > 0) {
      const seg = pending.shift() as string
      if (seg === '.') continue
      if (seg === '..') {
        current = hostPath.dirname(current)
        continue
      }
      const next = hostPath.join(current, seg)
      let s: Stats
      try {
        s = await fsp.lstat(next)
      } catch {
        // Nothing exists here. Walk on as if it were the directory a
        // mkdir -p would make: a later `..` can climb back out of it to
        // a link, which must still be followed and checked.
        current = next
        continue
      }
      if (s.isSymbolicLink() && (followLast || pending.length > 0)) {
        if (++hops > MAX_LINK_HOPS) {
          throw new FsError('EINVAL', path, 'Too many levels of symbolic links')
        }
        const target = await fsp.readlink(next)
        let rest = target
        if (hostPath.isAbsolute(target)) {
          current = hostPath.parse(target).root
          rest = target.slice(current.length)
        }
        pending.unshift(...rest.split(HOST_SEP).filter((p) => p !== ''))
        continue
      }
      current = next
    }
    if (!within(root, current)) {
      throw new FsError('EACCES', path, 'Permission denied (outside the root)')
    }
    return current
  }

  /** The first prefix of virtual path `abs` that is a link leading
   *  nowhere, if any. */
  async #danglingLinkOnTheWay(abs: string): Promise<string | undefined> {
    let prefix = ''
    for (const seg of abs.split('/').filter((s) => s !== '')) {
      prefix = `${prefix}/${seg}`
      let s: Stats
      try {
        s = await fsp.lstat(await this.#host(prefix, false))
      } catch {
        return undefined // nothing exists here, so no link below it
      }
      if (s.isSymbolicLink() && (await this.#statOrUndefined(prefix)) === undefined) return prefix
    }
    return undefined
  }

  /** `stat` of a path, or `undefined` when it's missing or refused. */
  async #statOrUndefined(path: string): Promise<Stats | undefined> {
    try {
      return await fsp.stat(await this.#host(path))
    } catch {
      return undefined
    }
  }
}

/** Whether host path `p` is `root` or lies under it. */
function within(root: string, p: string): boolean {
  const rel = hostPath.relative(root, p)
  return (
    rel === '' ||
    (rel !== '..' && !rel.startsWith(`..${hostPath.sep}`) && !hostPath.isAbsolute(rel))
  )
}

function metadata(s: Stats): FileMetadata {
  return {
    size: s.isDirectory() ? 0 : s.size,
    createdAt: new Date(s.birthtimeMs || s.ctimeMs).toISOString(),
    modifiedAt: new Date(s.mtimeMs).toISOString(),
    isDir: s.isDirectory(),
  }
}

async function walk(real: string, relPrefix: string, out: string[]): Promise<void> {
  const entries = await fsp.readdir(real, { withFileTypes: true })
  for (const e of entries) {
    const childReal = hostPath.join(real, e.name)
    const childRel = relPrefix === '' ? e.name : `${relPrefix}/${e.name}`
    out.push(childRel)
    if (e.isDirectory()) await walk(childReal, childRel, out)
  }
}
