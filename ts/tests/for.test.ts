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
