/**
 * Run an already-split command line against the command registry, as
 * `xargs` and `find -exec` do: no shell re-parsing, so an argument
 * holding spaces, quotes or `$` reaches the command exactly as it is,
 * and the command's output comes back as bytes.
 */

import { ByteStdin, ByteStdout } from '../bytes'
import type { CommandContext, CommandResult } from '../context'
import { TerminalError, commandFailure } from '../errors'
import type { FileSystem } from '../fs/protocol'

export interface Dispatched {
  /** What the command wrote to stdout, byte for byte, whether or not
   *  it succeeded. */
  readonly output: Uint8Array
  /** Its stderr, when it succeeded with a warning; `''` otherwise. */
  readonly stderr: string
  /** How it failed: missing (127), exited nonzero, or threw. */
  readonly failure?: TerminalError
}

/** Run `argv` (`[name, ...args]`) with empty stdin, through `ctx`'s
 *  registry, environment, signal and output sink. A failure is returned,
 *  not thrown, so the caller can pass on what the command wrote before
 *  it: `diff` exits 1 having printed a difference. */
export async function dispatchArgv(
  ctx: CommandContext,
  argv: readonly string[],
  fs: FileSystem = ctx.fs,
): Promise<Dispatched> {
  const [name, ...args] = argv as [string, ...string[]]
  const handler = ctx.commands.get(name)
  if (handler === undefined) {
    const failure = new TerminalError(`${name}: command not found`, { exitCode: 127 })
    return { output: new Uint8Array(), stderr: '', failure }
  }
  const stdout = new ByteStdout()
  let result: CommandResult | undefined
  try {
    result =
      (await handler({
        args,
        stdin: new ByteStdin(),
        stdout,
        fs,
        env: ctx.env,
        signal: ctx.signal,
        commands: ctx.commands,
        // Its output goes where the caller's does, so a guard that holds
        // for the caller (cat refusing binary for the transcript) holds.
        agentSink: ctx.agentSink,
      })) ?? undefined
  } catch (e) {
    const failure =
      e instanceof TerminalError
        ? e
        : new TerminalError(
            `${name}: execution error: ${e instanceof Error ? e.message : String(e)}`,
          )
    return { output: stdout.value(), stderr: '', failure }
  }
  if (result !== undefined && result.exitCode !== 0) {
    return { output: stdout.value(), stderr: '', failure: commandFailure(name, result) }
  }
  return { output: stdout.value(), stderr: result?.stderr ?? '' }
}

/** What a failure shows on stderr (`''` if it failed silently). */
export function stderrOf(e: TerminalError): string {
  return e.stderr === undefined ? e.message : e.stderr
}

/** Several commands' stderr as one, each as written: a newline is
 *  added only where one is missing, so blank lines survive. */
export function joinStderr(parts: readonly string[]): string {
  return parts
    .filter((p) => p !== '')
    .map((p) => (p.endsWith('\n') ? p : `${p}\n`))
    .join('')
}
