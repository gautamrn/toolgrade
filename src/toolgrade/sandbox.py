"""Give each test case its own copy of a folder of practice files."""

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

# Keeps a wrong folder, such as a whole project, from being sent to a model.
MAX_DESCRIPTION_LENGTH = 50_000


class SandboxError(Exception):
    """The practice files could not be read or copied."""


@contextmanager
def fresh_copy(folder: Path) -> Iterator[Path]:
    """Copy a folder to a temporary place, and delete the copy afterwards.

    This keeps cases from affecting each other. It isn't a security boundary: a
    server can still reach the rest of the computer.
    """
    # On Windows, a server that is slow to exit can briefly lock its folder.
    with TemporaryDirectory(prefix="toolgrade-", ignore_cleanup_errors=True) as parent:
        copy = Path(parent).resolve() / folder.resolve().name
        try:
            shutil.copytree(folder, copy)
        except OSError as error:
            raise SandboxError(f"could not copy '{folder}': {error}") from error
        yield copy


def describe_files(folder: Path) -> str:
    """List every file in a folder, with the contents of the text files."""
    if not folder.is_dir():
        raise SandboxError(f"'{folder}' is not a folder")
    parts: list[str] = []
    length = 0
    try:
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            part = _describe_file(path, path.relative_to(folder).as_posix())
            parts.append(part)
            length += len(part)
            if length > MAX_DESCRIPTION_LENGTH:
                raise SandboxError(f"'{folder}' has too much in it; use a small folder")
    except OSError as error:
        raise SandboxError(f"could not read '{folder}': {error}") from error
    if not parts:
        raise SandboxError(f"'{folder}' has no files in it")
    return "\n\n".join(parts)


def _describe_file(path: Path, name: str) -> str:
    size = path.stat().st_size
    if size > MAX_DESCRIPTION_LENGTH:
        return f"File {name} ({size} bytes, contents not shown)"
    try:
        return f"File {name}:\n{path.read_text(encoding='utf-8')}"
    except UnicodeDecodeError:
        return f"File {name} ({size} bytes, not text)"
