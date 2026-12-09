import json
import os
import subprocess
import time
from pathlib import Path

mapping = json.loads(os.environ["MINE_BUILD_DATABASES"])
with subprocess.Popen(
    ["psql", "-X", "-Atq", "-h", "127.0.0.1", "-U", "builder", "-d", mapping["mine"]],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
) as connection:
    connection.stdin.write("SELECT 1;\n")
    connection.stdin.flush()
    if connection.stdout.readline().strip() != "1":
        raise RuntimeError("Detached PostgreSQL connection failed")
    Path(os.environ["MINE_BUILD_RUN"], "detached-worker").write_text(str(os.getpid()))
    while True:
        time.sleep(0.1)
