"""Install a verified InterMine CDN snapshot into the local web application."""

import hashlib
import re
import shutil
import tarfile
import tempfile
from pathlib import Path

REVISION = "fcaf61dfc2d46b9c16991a8f6f83dcf072388515"
ARCHIVE = f"intermine-cdn-{REVISION}.tar.gz"
SHA256 = "d3de6e7314606e7823181a5adba0f0bfbeafd501a056d6f7c61879107791c592"


def install(archive, destination):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("InterMine CDN archive checksum mismatch")
    with tempfile.TemporaryDirectory() as directory:
        with tarfile.open(archive) as source:
            source.extractall(directory, filter="data")
        root = Path(directory) / f"CDN-{REVISION}"
        # These two upstream aliases point to nonexistent versions.
        for alias in [
            "js/intermine/im-tables/1.4.0/1.4.x",
            "js/intermine/im-tables/2.0.0/2.0.1",
        ]:
            (root / alias).unlink(missing_ok=True)
        destination.mkdir()
        for entry in root.iterdir():
            if entry.name in {"js", "css", "img"}:
                # Tomcat does not follow filesystem symlinks by default.
                shutil.copytree(entry, destination / entry.name, symlinks=False)


def verify_references(properties, destination):
    references = set(re.findall(r"=\s*CDN/(\S+)", properties))
    missing = sorted(path for path in references if not (destination / path).is_file())
    if missing:
        raise ValueError("Missing local CDN assets: " + ", ".join(missing))
