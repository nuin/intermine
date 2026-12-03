"""Do not start a writer until its supervisor has durably recorded its PID."""

import os
import sys

descriptor = int(sys.argv[1])
with os.fdopen(descriptor, "rb") as permission:
    if permission.read(1) != b"1":
        raise SystemExit(1)
os.execvpe(sys.argv[2], sys.argv[2:], os.environ)
