"""
Archive commands for the terminal interpreter.

Supports tar, gzip, gunzip, zip, and unzip operations.
"""

import gzip as gzip_module
import io
import posixpath
import re
import tarfile
import zipfile
from dataclasses import replace
from typing import TextIO

from termish.context import CommandContext, CommandResult
from termish.errors import TerminalError
from termish.fs import FileSystem

from ._argparse import CommandArgParser
from ._fserr import error_text


def gzip(ctx: CommandContext) -> CommandResult | None:
    """Compress files using gzip."""
    args, stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    # Pre-process: extract compression level flags (-1 through -9)
    compress_level = 9
    filtered_args: list[str] = []
    for arg in args:
        if re.fullmatch(r"-[1-9]", arg):
            compress_level = int(arg[1])
        else:
            filtered_args.append(arg)

    parser = CommandArgParser(prog="gzip", add_help=False)
    parser.add_argument("-d", "--decompress", action="store_true", help="Decompress")
    parser.add_argument("-k", "--keep", action="store_true", help="Keep original files")
    parser.add_argument("-f", "--force", action="store_true", help="Force overwrite")
    parser.add_argument("-c", "--stdout", action="store_true", help="Write to stdout")
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(filtered_args)
    if unknown:
        raise TerminalError(f"gzip: unknown arguments: {unknown}")

    if not parsed.files:
        # No file operands: compress or decompress stdin to stdout, as
        # gzip does when it is handed a pipe.  Empty stdin means nothing
        # was piped in, which is a usage error rather than a request to
        # compress nothing.
        data = stdin.buffer.read()
        if not data:
            raise TerminalError("gzip: no files specified")
        if parsed.decompress:
            try:
                result = gzip_module.decompress(data)
            except Exception:
                raise TerminalError("gzip: stdin: not in gzip format")
        else:
            result = gzip_module.compress(data, compresslevel=compress_level)
        stdout.flush()
        stdout.buffer.write(result)
        return None

    for path in parsed.files:
        try:
            if parsed.decompress:
                # Decompress
                if not path.endswith(".gz"):
                    raise TerminalError(f"gzip: {path}: unknown suffix -- ignored")

                content = fs.read(path)
                try:
                    result = gzip_module.decompress(content)
                except Exception as e:
                    raise TerminalError(f"gzip: {path}: {e}")

                if parsed.stdout:
                    stdout.flush()
                    stdout.buffer.write(result)
                else:
                    out_path = path[:-3]  # Remove .gz suffix
                    if fs.exists(out_path) and not parsed.force:
                        raise TerminalError(
                            f"gzip: {out_path} already exists; use -f to overwrite"
                        )
                    fs.write(out_path, result)
                    if not parsed.keep:
                        fs.remove(path)
            else:
                # Compress
                if path.endswith(".gz"):
                    raise TerminalError(
                        f"gzip: {path} already has .gz suffix -- unchanged"
                    )

                content = fs.read(path)
                result = gzip_module.compress(content, compresslevel=compress_level)

                if parsed.stdout:
                    # -c: write compressed data to stdout, keep original
                    stdout.flush()
                    stdout.buffer.write(result)
                else:
                    out_path = path + ".gz"
                    if fs.exists(out_path) and not parsed.force:
                        raise TerminalError(
                            f"gzip: {out_path} already exists; use -f to overwrite"
                        )
                    fs.write(out_path, result)
                    if not parsed.keep:
                        fs.remove(path)

        except FileNotFoundError:
            raise TerminalError(f"gzip: {path}: No such file or directory")
        except IsADirectoryError:
            raise TerminalError(f"gzip: {path}: Is a directory")


def gunzip(ctx: CommandContext) -> CommandResult | None:
    """Decompress gzip files. Equivalent to gzip -d."""
    # gunzip is just gzip with -d prepended
    return gzip(replace(ctx, args=["-d"] + ctx.args))


def zcat(ctx: CommandContext) -> CommandResult | None:
    """Decompress gzip files to stdout. Equivalent to gzip -dc.

    Unlike gzip -d, does not require a .gz suffix — any readable gzip
    file works, and with no file operands the compressed bytes are read
    from stdin. Registered as both ``zcat`` and ``gzcat``.
    """
    args, stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs

    parser = CommandArgParser(prog="zcat", add_help=False)
    parser.add_argument("-f", "--force", action="store_true", help="Ignored")
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"zcat: unknown arguments: {unknown}")

    def emit(content: bytes, label: str) -> None:
        try:
            result = gzip_module.decompress(content)
        except Exception:
            raise TerminalError(f"zcat: {label}: not in gzip format")
        stdout.flush()
        stdout.buffer.write(result)

    if not parsed.files:
        # No file operands: decompress stdin, as zcat does in a pipe.
        # Empty stdin means nothing was piped in, which is a usage error
        # rather than a request to decompress nothing.
        piped = stdin.buffer.read()
        if not piped:
            raise TerminalError("zcat: no files specified")
        emit(piped, "stdin")
        return None

    for path in parsed.files:
        try:
            content = fs.read(path)
        except FileNotFoundError:
            raise TerminalError(f"zcat: {path}: No such file or directory")
        except IsADirectoryError:
            raise TerminalError(f"zcat: {path}: Is a directory")

        emit(content, path)


def tar(ctx: CommandContext) -> CommandResult | None:
    """Create or extract tar archives."""
    args, _stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    # Support traditional no-dash form: tar czf archive.tar.gz → tar -czf archive.tar.gz
    if args and not args[0].startswith("-") and any(c in args[0] for c in "cxt"):
        args = ["-" + args[0]] + args[1:]

    parser = CommandArgParser(prog="tar", add_help=False)
    parser.add_argument("-c", "--create", action="store_true", help="Create archive")
    parser.add_argument("-x", "--extract", action="store_true", help="Extract archive")
    parser.add_argument(
        "-t", "--list", action="store_true", help="List archive contents"
    )
    parser.add_argument("-f", "--file", type=str, help="Archive file")
    parser.add_argument(
        "-z", "--gzip", action="store_true", help="Use gzip compression"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    parser.add_argument("-C", "--directory", type=str, help="Change to directory")
    parser.add_argument("--strip-components", type=int, default=0)
    parser.add_argument("files", nargs="*")

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"tar: unknown arguments: {unknown}")

    # Validate mode - exactly one of -c, -x, -t required
    modes = [parsed.create, parsed.extract, parsed.list]
    if sum(modes) != 1:
        raise TerminalError("tar: exactly one of -c, -x, -t must be specified")

    if not parsed.file:
        raise TerminalError("tar: -f option is required")

    archive_path = parsed.file
    target_dir = parsed.directory or fs.getcwd()

    if parsed.create:
        _tar_create(
            archive_path,
            parsed.files,
            parsed.directory,
            parsed.gzip,
            parsed.verbose,
            stdout,
            fs,
        )
    elif parsed.extract:
        _tar_extract(
            archive_path,
            target_dir,
            parsed.gzip,
            parsed.verbose,
            parsed.strip_components,
            stdout,
            fs,
        )
    elif parsed.list:
        _tar_list(archive_path, parsed.gzip, stdout, fs)


def _tar_create(
    archive_path: str,
    files: list[str],
    chdir: str | None,
    use_gzip: bool,
    verbose: bool,
    stdout: TextIO,
    fs: FileSystem,
) -> None:
    """Create a tar archive."""
    if not files:
        raise TerminalError("tar: no files specified for archive")

    # Create tar in memory
    buffer = io.BytesIO()
    mode = "w:gz" if use_gzip else "w"

    try:
        with tarfile.open(fileobj=buffer, mode=mode) as tf:
            for file_path in files:
                # -C dir: look up files under dir; archive name stays as written.
                # posixpath.join leaves absolute file_path unchanged; normpath
                # collapses `.`/`..` so the FS sees a clean path.
                lookup = posixpath.normpath(posixpath.join(chdir or "", file_path))
                _add_to_tar(tf, lookup, file_path, verbose, stdout, fs)
    except Exception as e:
        raise TerminalError(f"tar: error creating archive: {e}")

    try:
        fs.write(archive_path, buffer.getvalue())
    except OSError as e:
        raise TerminalError(f"tar: {archive_path}: {error_text(e)}")


def _add_to_tar(
    tf: tarfile.TarFile,
    file_path: str,
    arcname: str,
    verbose: bool,
    stdout: TextIO,
    fs: FileSystem,
) -> None:
    """Recursively add a file or directory to a tar archive."""
    if not fs.exists(file_path):
        raise TerminalError(f"tar: {file_path}: No such file or directory")

    if fs.isdir(file_path):
        # Add directory entry
        info = tarfile.TarInfo(name=arcname.rstrip("/") + "/")
        info.type = tarfile.DIRTYPE
        tf.addfile(info)
        if verbose:
            stdout.write(f"{arcname}/\n")

        # Recursively add contents
        for name in fs.list(file_path):
            child_path = posixpath.join(file_path, name)
            child_arcname = posixpath.join(arcname, name)
            _add_to_tar(tf, child_path, child_arcname, verbose, stdout, fs)
    else:
        # Add file
        content = fs.read(file_path)
        info = tarfile.TarInfo(name=arcname)
        info.size = len(content)
        tf.addfile(info, io.BytesIO(content))
        if verbose:
            stdout.write(f"{arcname}\n")


def _tar_extract(
    archive_path: str,
    target_dir: str,
    use_gzip: bool,
    verbose: bool,
    strip_components: int,
    stdout: TextIO,
    fs: FileSystem,
) -> None:
    """Extract a tar archive."""
    try:
        content = fs.read(archive_path)
    except FileNotFoundError:
        raise TerminalError(f"tar: {archive_path}: No such file or directory")

    buffer = io.BytesIO(content)
    mode = "r:gz" if use_gzip else "r:*"  # r:* auto-detects compression

    try:
        with tarfile.open(fileobj=buffer, mode=mode) as tf:
            for member in tf.getmembers():
                # Security: prevent path traversal with ..
                if ".." in member.name:
                    raise TerminalError(
                        f"tar: {member.name}: path traversal detected, skipping"
                    )

                # Strip leading slashes (like real tar)
                safe_name = member.name.lstrip("/")
                if not safe_name:
                    continue

                # Strip path components
                if strip_components > 0:
                    parts = safe_name.split("/")
                    parts = parts[strip_components:]
                    if not parts or (len(parts) == 1 and parts[0] == ""):
                        continue
                    safe_name = "/".join(parts)

                # Skip macOS AppleDouble resource fork files (._*)
                basename = posixpath.basename(safe_name)
                if basename.startswith("._"):
                    continue

                out_path = posixpath.join(target_dir, safe_name)

                if member.isdir():
                    fs.makedirs(out_path, exist_ok=True)
                elif member.isfile():
                    # Ensure parent directory exists
                    parent = posixpath.dirname(out_path)
                    if parent:
                        fs.makedirs(parent, exist_ok=True)

                    # Extract file content
                    extracted = tf.extractfile(member)
                    if extracted:
                        fs.write(out_path, extracted.read())

                if verbose:
                    stdout.write(f"{_listed_name(member)}\n")
    except tarfile.TarError as e:
        raise TerminalError(f"tar: error reading archive: {e}")


def _tar_list(
    archive_path: str, use_gzip: bool, stdout: TextIO, fs: FileSystem
) -> None:
    """List contents of a tar archive."""
    try:
        content = fs.read(archive_path)
    except FileNotFoundError:
        raise TerminalError(f"tar: {archive_path}: No such file or directory")

    buffer = io.BytesIO(content)
    mode = "r:gz" if use_gzip else "r:*"

    try:
        with tarfile.open(fileobj=buffer, mode=mode) as tf:
            for member in tf.getmembers():
                stdout.write(f"{_listed_name(member)}\n")
    except tarfile.TarError as e:
        raise TerminalError(f"tar: error reading archive: {e}")


def zip_cmd(ctx: CommandContext) -> CommandResult | None:
    """Create zip archives."""
    args, _stdin, _stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    parser = CommandArgParser(prog="zip", add_help=False)
    parser.add_argument(
        "-r", "--recurse-paths", action="store_true", help="Recurse into directories"
    )
    parser.add_argument("zipfile", help="Archive file to create")
    parser.add_argument("files", nargs="*", help="Files to add")

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"zip: unknown arguments: {unknown}")

    if not parsed.files:
        raise TerminalError("zip: no files specified")

    archive_path = parsed.zipfile
    if not archive_path.endswith(".zip"):
        archive_path += ".zip"

    # Create zip in memory
    buffer = io.BytesIO()

    try:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in parsed.files:
                _add_to_zip(zf, file_path, file_path, parsed.recurse_paths, fs)
    except Exception as e:
        raise TerminalError(f"zip: error creating archive: {e}")

    try:
        fs.write(archive_path, buffer.getvalue())
    except OSError as e:
        raise TerminalError(f"zip: {archive_path}: {error_text(e)}")


def _add_to_zip(
    zf: zipfile.ZipFile,
    file_path: str,
    arcname: str,
    recursive: bool,
    fs: FileSystem,
) -> None:
    """Add a file or directory to a zip archive."""
    if not fs.exists(file_path):
        raise TerminalError(f"zip: {file_path}: No such file or directory")

    if fs.isdir(file_path):
        if not recursive:
            raise TerminalError(f"zip: {file_path}: is a directory (use -r to include)")

        # Add directory entry (trailing slash indicates directory)
        zf.writestr(arcname.rstrip("/") + "/", "")

        # Recursively add contents
        for name in fs.list(file_path):
            child_path = posixpath.join(file_path, name)
            child_arcname = posixpath.join(arcname, name)
            _add_to_zip(zf, child_path, child_arcname, recursive, fs)
    else:
        # Add file
        content = fs.read(file_path)
        zf.writestr(arcname, content)


def unzip(ctx: CommandContext) -> CommandResult | None:
    """Extract zip archives."""
    args, _stdin, stdout, fs = ctx.args, ctx.stdin, ctx.stdout, ctx.fs
    parser = CommandArgParser(prog="unzip", add_help=False)
    parser.add_argument(
        "-l", "--list", action="store_true", help="List archive contents"
    )
    parser.add_argument("-d", "--directory", type=str, help="Extract to directory")
    parser.add_argument(
        "-o",
        "--overwrite",
        action="store_true",
        help="Overwrite files without prompting",
    )
    parser.add_argument("zipfile", help="Archive file to extract")
    parser.add_argument(
        "files", nargs="*", help="Specific files to extract (default: all)"
    )

    parsed, unknown = parser.parse_known_args(args)
    if unknown:
        raise TerminalError(f"unzip: unknown arguments: {unknown}")

    archive_path = parsed.zipfile
    target_dir = parsed.directory or fs.getcwd()

    try:
        content = fs.read(archive_path)
    except FileNotFoundError:
        raise TerminalError(f"unzip: cannot find {archive_path}")

    buffer = io.BytesIO(content)

    try:
        with zipfile.ZipFile(buffer, "r") as zf:
            if parsed.list:
                # List mode
                stdout.write(f"Archive:  {archive_path}\n")
                stdout.write("  Length      Name\n")
                stdout.write("---------  ----\n")
                total_size = 0
                for info in zf.infolist():
                    stdout.write(f"{info.file_size:9}  {info.filename}\n")
                    total_size += info.file_size
                stdout.write("---------  ----\n")
                stdout.write(f"{total_size:9}  {len(zf.infolist())} files\n")
            else:
                # Extract mode
                members_to_extract = parsed.files if parsed.files else None

                for info in zf.infolist():
                    # Filter by requested files if specified
                    if members_to_extract and info.filename not in members_to_extract:
                        continue

                    # Security: prevent path traversal with ..
                    if ".." in info.filename:
                        raise TerminalError(
                            f"unzip: {info.filename}: path traversal detected, skipping"
                        )

                    # Strip leading slashes (like real unzip)
                    safe_name = info.filename.lstrip("/")
                    if not safe_name:
                        continue

                    # Skip macOS AppleDouble resource fork files (._*)
                    basename = posixpath.basename(safe_name)
                    if basename.startswith("._"):
                        continue

                    out_path = posixpath.join(target_dir, safe_name)

                    if info.is_dir():
                        fs.makedirs(out_path, exist_ok=True)
                    else:
                        # Ensure parent directory exists
                        parent = posixpath.dirname(out_path)
                        if parent:
                            fs.makedirs(parent, exist_ok=True)

                        # Check for existing file
                        if fs.exists(out_path) and not parsed.overwrite:
                            stdout.write(f"  skipping: {safe_name} (already exists)\n")
                            continue

                        # Extract file content
                        fs.write(out_path, zf.read(info.filename))
                        stdout.write(f"  inflating: {safe_name}\n")

    except zipfile.BadZipFile:
        raise TerminalError(f"unzip: {archive_path}: not a valid zip file")
    except Exception as e:
        raise TerminalError(f"unzip: error extracting archive: {e}")


def _listed_name(member: tarfile.TarInfo) -> str:
    """A member as tar lists it: a directory with a trailing slash, as
    GNU tar stores and shows one."""
    name = member.name
    return name + "/" if member.isdir() and not name.endswith("/") else name
