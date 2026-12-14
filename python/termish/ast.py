"""
Abstract Syntax Tree (AST) definitions for the terminal command language.

This module defines the structured object model used to represent parsed
shell commands. It relies on frozen dataclasses for immutability.
"""

from dataclasses import dataclass, field
from typing import Literal

# Types of I/O redirection:
# <    : Input from file
# >    : Output to file (overwrite)
# >>   : Output to file (append)
# <<   : Here-document (inline input; content carried on the node)
# 2>   : Stderr to file (overwrite); /dev/null discards
# 2>>  : Stderr to file (append)
# 2>&1 : Stderr merged into stdout (into the pipe)
RedirectType = Literal["<", ">", ">>", "<<", "2>", "2>>", "2>&1"]

# Operators between pipelines:
# ;  : Always execute next (bash-style unconditional)
# && : Execute next only if previous succeeded
# || : Execute next only if previous failed
Operator = Literal[";", "&&", "||"]


@dataclass(frozen=True)
class Node:
    """Base class for all terminal AST nodes."""

    pass


@dataclass(frozen=True)
class Redirect(Node):
    """
    Represents an I/O redirection attached to a command.

    Attributes:
        type: The type of redirection (read, write, append, heredoc).
        target: The target filename (for ``<<``: the delimiter word,
            kept for display/debugging).
        content: Inline input body — only set for ``<<`` heredocs.
    """

    type: RedirectType
    target: str
    content: str | None = None


@dataclass(frozen=True)
class Capture(Node):
    """A whole argument or assignment value supplied by one pipeline."""

    pipeline: "Pipeline"


@dataclass(frozen=True)
class Command(Node):
    """
    Represents a single executable command invocation.

    Example: `grep -r "pattern" .`

    Attributes:
        name: The name of the executable (e.g., 'grep').
        args: List of string arguments (e.g., ['-r', 'pattern', '.']).
        redirects: List of redirections associated with this command.
    """

    name: str
    args: list[str | Capture] = field(default_factory=list)
    redirects: list[Redirect] = field(default_factory=list)


@dataclass(frozen=True)
class ForLoop(Node):
    """Expand words once, then run the body with each value."""

    name: str
    words: list[str]
    body: "Script"


@dataclass(frozen=True)
class Conditional(Node):
    """Try conditions in order, running at most one body."""

    branches: list[tuple["Script", "Script"]]
    otherwise: "Script | None"


@dataclass(frozen=True)
class Pipeline(Node):
    """
    Represents a sequence of commands connected by pipes.

    Example: `ls -la | grep .py`

    Attributes:
        commands: List of Command nodes to be executed in sequence,
                  with stdout of one piped to stdin of the next.
    """

    commands: list[Command]
    loop: ForLoop | None = None
    conditional: Conditional | None = None
    assignment: tuple[str, str | Capture] | None = None


@dataclass(frozen=True)
class Script(Node):
    """
    Represents a full script containing multiple pipelines.

    Example:
        cd /tmp && ls -la | grep .log

    Attributes:
        pipelines: List of Pipeline nodes to be executed.
        operators: Operators between pipelines. operators[i] separates
                   pipelines[i] and pipelines[i+1]. Length is len(pipelines) - 1.
    """

    pipelines: list[Pipeline]
    operators: list[Operator] = field(default_factory=list)
