"""Small account checkpoints and OS locks; no extra problem data or background job."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import time


def read_config(directory):
    path = Path(directory) / "config.json"
    value = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(value, dict):
        raise ValueError("The account configuration is not valid")
    return value


def write_config(directory, value):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".cp-log-config-",
                                         suffix=".tmp", dir=directory, delete=False) as output:
            temporary = Path(output.name)
            json.dump(value, output)
        os.replace(temporary, directory / "config.json")
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


@contextmanager
def file_lock(path, *, wait=0):
    """Locks release on process exit; retained files contain only one lock byte."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if not path.stat().st_size:
            stream.write(b"0")
            stream.flush()
        deadline = time.monotonic() + wait
        locked = False
        while True:
            try:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(.1)
        try:
            yield locked
        finally:
            if locked:
                stream.seek(0)
                if os.name == "nt":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_UN)
