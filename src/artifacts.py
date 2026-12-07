"""Publish generated artifacts without truncating an existing destination."""
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def staged_output(path: Path):
    """Replace the destination only after the writer finishes successfully."""
    with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as stream:
        staged = Path(stream.name)
    try:
        yield staged
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
