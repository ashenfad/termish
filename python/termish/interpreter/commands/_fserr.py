"""A filesystem error as a terminal shows it."""

_TEXT: dict[type[OSError], str] = {
    FileNotFoundError: "No such file or directory",
    IsADirectoryError: "Is a directory",
    NotADirectoryError: "Not a directory",
    FileExistsError: "File exists",
    PermissionError: "Permission denied",
}


def fs_error_text(e: OSError) -> str:
    """``No such file or directory`` and the like for ``e``; its own
    ``strerror`` (or message) for any other kind."""
    for kind, text in _TEXT.items():
        if isinstance(e, kind):
            return text
    return e.strerror or str(e)


def error_text(e: BaseException) -> str:
    """What a terminal shows for ``e``: an OSError as its standard text
    (never ``[Errno 2] ...: '/abs/path'``), anything else as its message.

    A PermissionError raised with only a message (no errno) is a
    filesystem explaining its refusal ("this workspace is a frozen
    snapshot ..."), so its message is kept.
    """
    if isinstance(e, PermissionError) and e.errno is None and str(e):
        return str(e)
    return fs_error_text(e) if isinstance(e, OSError) else str(e)
