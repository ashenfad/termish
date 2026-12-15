import { expect, it } from 'vitest'
import { MemoryFS } from '../src/fs/memory'
import { ParseError, execute } from '../src/index'

it('restores the host binding on cancellation between iterations', async () => {
  const env = { x: 'original' }
  const controller = new AbortController()
  await expect(
    execute('for x in a b; do observe; done', new MemoryFS(), {
      env,
      signal: controller.signal,
      commands: {
        observe: async (ctx) => {
          ctx.env.seen = ctx.env.x as string
          controller.abort()
        },
      },
    }),
  ).rejects.toMatchObject({ exitCode: 130 })
  expect(env).toEqual({ x: 'original', seen: 'a' })
})

it('does not run earlier commands when the loop is malformed', async () => {
  const fs = new MemoryFS()
  await expect(execute('touch before; for x in a; do echo hi; done &&', fs)).rejects.toBeInstanceOf(
    ParseError,
  )
  expect(await execute('ls', fs)).toBe('')
})

it('restores nested bindings and gives the next script a fresh budget', async () => {
  const fs = new MemoryFS()
  const env = { x: 'original' }
  await expect(
    execute(
      'for x in a; do for y in b; do x=changed; for z in {1..9999}; do echo no; done; done; done',
      fs,
      { env },
    ),
  ).rejects.toThrow('more than 10000 iterations')
  expect(env).toEqual({ x: 'original' })
  expect(await execute('for x in {1..10000}; do true; done', fs, { env })).toBe('')
})
