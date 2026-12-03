import hashlib
import json
import os
import tempfile
from pathlib import Path


def digest(path):
    checksum = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_write(path, data):
    path = Path(path)
    descriptor, temporary = tempfile.mkstemp(prefix=".publish-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
        fsync_directory(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def inventory(paths):
    result = {}
    for root in sorted(map(Path, paths)):
        if root.resolve() != root.absolute():
            raise ValueError("Input symlink or noncanonical path: " + str(root))
        if not root.exists():
            raise ValueError("Missing input: " + str(root))
        entries = [root, *sorted(root.rglob("*"))] if root.is_dir() else [root]
        for path in entries:
            if path.is_symlink():
                raise ValueError("Input symlink is unsupported: " + str(path))
            if path.is_file():
                result[str(path)] = digest(path)
            elif path.is_dir():
                result[str(path)] = "directory"
            else:
                raise ValueError("Input is not a regular file: " + str(path))
    return result


def sync_inventory(paths):
    contents = inventory(paths)
    for path, checksum in contents.items():
        if checksum == "directory":
            fsync_directory(path)
        else:
            with Path(path).open("rb") as stream:
                os.fsync(stream.fileno())
    return contents
