import { expect, it } from 'vitest'
import { MemoryFS } from '../src/fs/memory'
import { execute } from '../src/interpreter'

it('find never lists pruned directories or beyond maxdepth', async () => {
  const listings: Array<[string, boolean]> = []
  class RecordingFS extends MemoryFS {
    override async listDetailed(path = '.', opts: { recursive?: boolean } = {}) {
      listings.push([path, opts.recursive ?? false])
      return super.listDetailed(path, opts)
    }
  }
  const fs = new RecordingFS()
  await fs.mkdir('/d/skip/sub', { parents: true })
  await fs.mkdir('/d/keep/sub', { parents: true })
  await fs.write('/d/keep/file', new Uint8Array())
  const out = await execute('find d -maxdepth 2 -name skip -prune -o -type f -print', fs)
  expect(out).toBe('d/keep/file\n')
  expect(listings).toEqual([
    ['d', false],
    ['d/keep', false],
  ])
})
