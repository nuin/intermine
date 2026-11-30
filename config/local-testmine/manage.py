"""Manage the isolated local biological test mine without touching existing databases."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from local_env import docker_environment

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).resolve().parent
STATE = ROOT / "intermine/build/yeastmine-test"
DATABASE = "yeastmine_test"
USER_RELATIONS_SQL = """SELECT count(*) FROM pg_class c
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname NOT IN ('pg_catalog','information_schema')
AND n.nspname NOT LIKE 'pg_toast%' AND n.nspname NOT LIKE 'pg_temp_%'
AND c.relkind IN ('r','p','v','m','S','f')"""


def verify_archive(archive, checksum):
    match = re.fullmatch(
        r"([a-fA-F0-9]{64})\s+\*?([^\r\n]+)\s*", checksum.read_text().strip()
    )
    if not match:
        raise ValueError("Invalid SHA-256 checksum file")
    if match[2] != archive.name:
        raise ValueError("Checksum filename differs from the supplied archive")
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        if stream.read(5) != b"PGDMP":
            raise ValueError("Expected a PostgreSQL custom-format archive")
        stream.seek(0)
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != match[1].lower():
        raise ValueError("Archive checksum mismatch")
    return digest.hexdigest()


def initialize(state=STATE):
    state = state.resolve()
    if any(character in str(state) for character in "\n\r'\\"):
        raise ValueError("State directory cannot contain dotenv control characters")
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    state.chmod(0o700)
    descriptor = os.open(state / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as output:
        output.write("TESTMINE_DB_PASSWORD=" + secrets.token_urlsafe(32) + "\n")
        output.write("TESTMINE_STATE='" + str(state) + "'\n")
    for directory in ["input", "logs", "model", "deploy", "evidence"]:
        (state / directory).mkdir(exist_ok=True)


def compose(*arguments, capture=False, output=None):
    environment = docker_environment(STATE)
    command = [
        "docker",
        "--host",
        environment["DOCKER_HOST"],
        "compose",
        "--project-name",
        "intermine-yeastmine-test",
        "--env-file",
        str(STATE / ".env"),
        "-f",
        str(CONFIG / "compose.yaml"),
        *arguments,
    ]
    return subprocess.run(
        command,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else output,
        stderr=subprocess.STDOUT if output else None,
        env=environment,
    )


def database_sql(sql, database=DATABASE):
    return compose(
        "exec",
        "-T",
        "database",
        "psql",
        "-X",
        "--no-password",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "postgres",
        "-d",
        database,
        "-Atq",
        "-c",
        sql,
        capture=True,
    ).stdout


def require_empty_database(count):
    if count.strip() != "0":
        raise ValueError(
            "Restore requires an empty local database; existing data was preserved"
        )


def run_builder(target):
    log = STATE / "logs" / (target + ".log")
    with log.open("w") as output:
        log.chmod(0o600)
        compose("run", "--rm", "builder", target, output=output)


def prepare_runtime():
    import runtime
    from benchmark import require_snapshot

    require_snapshot(
        json.loads((STATE / "evidence/restore.json").read_text())["sha256"]
    )
    compose("up", "-d", "--wait", "database")
    runtime.validate_database_model(
        STATE / "model/genomic_model.xml",
        database_sql("SELECT value FROM intermine_metadata WHERE key='model'"),
    )
    runtime.prepare()
    compose("build", "builder")
    run_builder("model")
    runtime.validate_model_classes(
        STATE / "model/genomic_model.xml", STATE / "deploy/yeastmine/WEB-INF/classes"
    )
    runtime.package_war()
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "config/lib/verify_war.py"),
            str(STATE / "deploy/yeastmine.war"),
        ],
        check=True,
    )
    compose("build", "app")


@contextmanager
def profile_lock():
    descriptor = os.open(STATE / "profile.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Profile initialization is already running") from error
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def initialize_profile():
    with profile_lock():
        require_empty_database(
            database_sql(USER_RELATIONS_SQL, database="yeastmine_test_profile")
        )
        for target in ["profile", "profile-metadata", "profile-user"]:
            run_builder(target)
        if (
            database_sql(
                "SELECT count(*) FROM userprofile", database="yeastmine_test_profile"
            ).strip()
            != "1"
        ):
            raise ValueError(
                "Local admin profile initialization did not create exactly one user"
            )


def benchmark(args):
    import benchmark as benchmark_module

    benchmark_module.run(args.label, args.baseline)


def restart():
    compose("stop")
    compose("up", "-d", "--wait")


def restore(archive, checksum):
    archive = archive.resolve()
    if archive.parent != (STATE / "input").resolve():
        raise ValueError("Place the archive in this stack's input directory")
    digest = verify_archive(archive, checksum)
    from benchmark import require_snapshot

    require_snapshot(digest)
    compose("up", "-d", "--wait", "database")
    require_empty_database(database_sql(USER_RELATIONS_SQL))
    started = time.monotonic()
    with (STATE / "logs/restore.log").open("x") as output:
        compose(
            "exec",
            "-T",
            "database",
            "pg_restore",
            "--exit-on-error",
            "--verbose",
            "--no-owner",
            "--no-privileges",
            "--jobs=2",
            "--role=testmine",
            "-U",
            "postgres",
            "--dbname=" + DATABASE,
            "/input/" + archive.name,
            output=output,
        )
    database_sql("CREATE EXTENSION IF NOT EXISTS pg_stat_statements; ANALYZE;")
    model = database_sql("SELECT value FROM intermine_metadata WHERE key='model'")
    if not model.lstrip().startswith("<"):
        raise ValueError("Restored database did not contain the genomic model")
    (STATE / "model/genomic_model.xml").write_text(model)
    for key, filename in [
        ("keyDefs", "genomic_keyDefs.properties"),
        ("objectStoreSummary", "objectstoresummary.properties"),
    ]:
        value = database_sql(
            "SELECT value FROM intermine_metadata WHERE key='" + key + "'"
        )
        if not value.strip():
            raise ValueError("Missing stored metadata: " + key)
        (STATE / "model" / filename).write_text(value)
    evidence = {
        "archive": archive.name,
        "sha256": digest,
        "restoreSeconds": time.monotonic() - started,
        "tables": int(database_sql("SELECT count(*) FROM pg_stat_user_tables")),
        "databaseBytes": int(
            database_sql("SELECT pg_database_size(current_database())")
        ),
    }
    (STATE / "evidence/restore.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    actions = {
        "init": lambda args: initialize(),
        "start": lambda args: compose("up", "-d", "--wait"),
        "stop": lambda args: compose("stop"),
        "restart": lambda args: restart(),
        "status": lambda args: compose("ps"),
        "prepare": lambda args: prepare_runtime(),
        "profile": lambda args: initialize_profile(),
        "search": lambda args: run_builder("search"),
    }
    for name, action in actions.items():
        subcommands.add_parser(name).set_defaults(action=action)
    restore_parser = subcommands.add_parser("restore")
    restore_parser.add_argument("--archive", required=True, type=Path)
    restore_parser.add_argument("--checksum", required=True, type=Path)
    restore_parser.set_defaults(
        action=lambda args: restore(args.archive, args.checksum)
    )
    benchmark_parser = subcommands.add_parser("benchmark")
    benchmark_parser.add_argument("--label", required=True)
    benchmark_parser.add_argument("--baseline", type=Path)
    benchmark_parser.set_defaults(action=benchmark)
    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
