/**
 * AST node types for the terminal command language.
 *
 * Mirrors termish-py's `ast.py` shapes. All nodes are plain objects
 * (frozen at construction, conventionally treated as immutable).
 *
 * Grammar:
 *
 *   Script   = Pipeline { (";" | "&&" | "||" | "\n") Pipeline }*
 *   Pipeline = Command { "|" Command }* | "for" Name "in" Word* ";" "do" Script "done"
 *            | "if" Script "then" Script { "elif" Script "then" Script }* [ "else" Script ] "fi"
 *   Command  = Word { Arg | Redirect }*
 */

/** I/O redirection kinds.
 * - `'<'`    read input from a file
 * - `'>'`    write output to a file (overwrite)
 * - `'>>'`   write output to a file (append)
 * - `'<<'`   read literal inline input from a heredoc
 * - `'2>'`   write stderr to a file (overwrite)
 * - `'2>>'`  write stderr to a file (append)
 * - `'2>&1'` merge stderr into stdout
 */
export type RedirectType = '<' | '>' | '>>' | '<<' | '2>' | '2>>' | '2>&1'

/** Operators between pipelines.
 * - `';'`  always run the next pipeline
 * - `'&&'` run the next pipeline only if the previous succeeded
 * - `'||'` run the next pipeline only if the previous failed
 */
export type Operator = ';' | '&&' | '||'

/** A single I/O redirection on a command. */
export interface Redirect {
  readonly type: RedirectType
  /** Filename for file redirects; delimiter word for heredocs; `'1'`
   *  for `2>&1`. */
  readonly target: string
  /** Literal inline body. Present only for `<<` heredocs. */
  readonly content?: string
}

/** A whole argument or assignment value supplied by one pipeline. */
export interface Capture {
  readonly pipeline: Pipeline
}

/** A single executable command invocation. */
export interface Command {
  readonly name: string
  readonly args: readonly (string | Capture)[]
  readonly redirects: readonly Redirect[]
}

/** A sequence of commands connected by pipes (stdout → stdin). */
export interface Pipeline {
  readonly commands: readonly Command[]
  readonly assignment?: { name: string; value: string | Capture }
  /** Try conditions in order, running at most one body. */
  readonly conditional?: {
    readonly branches: readonly { condition: Script; body: Script }[]
    readonly otherwise: Script | null
  }
  /** Replaces commands for a standalone loop. */
  readonly loop?: {
    readonly name: string
    readonly words: readonly string[]
    readonly body: Script
  }
}

/** A full script: pipelines joined by operators.
 * `operators[i]` separates `pipelines[i]` and `pipelines[i+1]`;
 * `operators.length === pipelines.length - 1`. */
export interface Script {
  readonly pipelines: readonly Pipeline[]
  readonly operators: readonly Operator[]
}
