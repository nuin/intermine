import hashlib
import json
import os
import re
import subprocess


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def literal(value):
    return "'" + value.replace("'", "''") + "'"


class OwnershipError(ValueError):
    pass


class Postgres:
    def __init__(self, config):
        self.config = config
        self.descriptors = ()
        self.guard = None

    def execute(self, program, arguments, input_text=None):
        environment = {
            key: value for key, value in os.environ.items() if not key.startswith("PG")
        }
        environment.update(
            PGHOST=self.config["host"],
            PGPORT=str(self.config["port"]),
            PGUSER=self.config["user"],
            PGAPPNAME="mine-build",
            PGCONNECT_TIMEOUT="10",
        )
        for key in ("PGPASSFILE", "PGPASSWORD"):
            if key in os.environ:
                environment[key] = os.environ[key]
        process = subprocess.Popen(
            [program, *arguments],
            stdin=subprocess.PIPE,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=environment,
            pass_fds=self.descriptors,
        )
        try:
            while True:
                if self.guard is not None:
                    self.guard()
                try:
                    output, error = process.communicate(input=input_text, timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    input_text = None
        except BaseException:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            raise
        if process.returncode:
            raise RuntimeError(program + " failed: " + error.strip())
        return output.strip()

    def sql(self, query, database="postgres"):
        return self.execute(
            "psql", ["-X", "-v", "ON_ERROR_STOP=1", "-Atq", "-d", database], query
        )

    def exists(self, database):
        return (
            self.sql(
                "SELECT count(*) FROM pg_database WHERE datname=" + literal(database)
            )
            == "1"
        )

    def create(self, database, run_id):
        self.sql("CREATE DATABASE " + identifier(database))
        self.sql(
            "COMMENT ON DATABASE "
            + identifier(database)
            + " IS "
            + literal("mine-build:" + run_id)
        )

    def assert_owned(self, database, run_id):
        owner = self.sql(
            "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname="
            + literal(database)
        )
        if owner != "mine-build:" + run_id:
            raise OwnershipError("Database ownership mismatch: " + database)

    def quiescent(self, mapping):
        names = ",".join(literal(value) for value in mapping.values())
        active = self.sql(
            "SELECT backend_type || ': ' || count(*) FROM pg_stat_activity WHERE datname IN ("
            + names
            + ") AND pid <> pg_backend_pid() AND backend_type <> 'autovacuum worker' "
            "GROUP BY backend_type ORDER BY backend_type"
        )
        if active:
            raise RuntimeError(
                "Build databases still have connections ("
                + active.replace("\n", ", ")
                + "); stop their writers before recovery"
            )

    def drop(self, database, run_id):
        if self.exists(database):
            self.assert_owned(database, run_id)
            self.quiescent({"database": database})
            self.sql("DROP DATABASE " + identifier(database))

    def size(self, mapping):
        if not mapping:
            return 0
        names = ",".join(literal(value) for value in mapping.values())
        return int(
            self.sql(
                "SELECT coalesce(sum(pg_database_size(oid)),0) FROM pg_database WHERE datname IN ("
                + names
                + ")"
            )
        )

    def inspect(self, database):
        schema = self.execute(
            "pg_dump", ["--schema-only", "--no-owner", "--no-acl", "-d", database]
        )
        schema = "\n".join(
            line
            for line in schema.splitlines()
            if not line.startswith(("\\restrict ", "\\unrestrict "))
        )
        tables = json.loads(
            self.sql(
                "SELECT coalesce(json_agg(format('%I.%I',n.nspname,c.relname) ORDER BY n.nspname,c.relname),'[]') "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.relkind IN ('r','m') AND n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'",
                database,
            )
        )
        counts = {
            table: int(self.sql("SELECT count(*) FROM " + table, database))
            for table in tables
        }
        sequences = json.loads(
            self.sql(
                "SELECT coalesce(json_agg(format('%I.%I',schemaname,sequencename) ORDER BY schemaname,sequencename),'[]') FROM pg_sequences",
                database,
            )
        )
        values = {
            sequence: self.sql(
                "SELECT last_value, is_called FROM " + sequence, database
            )
            for sequence in sequences
        }
        objects = self.sql(
            "SELECT m.oid, l.pageno, md5(l.data) FROM pg_largeobject_metadata m LEFT JOIN pg_largeobject l ON l.loid=m.oid ORDER BY m.oid,l.pageno",
            database,
        )
        return {
            "schema": hashlib.sha256(schema.encode()).hexdigest(),
            "rows": counts,
            "sequences": values,
            "large_objects": hashlib.sha256(objects.encode()).hexdigest(),
        }

    def dump(self, database, path):
        self.execute(
            "pg_dump",
            ["-Fc", "--no-owner", "--no-acl", "-f", str(path), "-d", database],
        )
        with path.open("rb") as archive:
            os.fsync(archive.fileno())
        self.execute("pg_restore", ["--list", str(path)])

    def restore(self, database, path):
        self.execute(
            "pg_restore",
            [
                "--exit-on-error",
                "--single-transaction",
                "--no-owner",
                "--no-acl",
                "-d",
                database,
                str(path),
            ],
        )

    def cluster_id(self):
        value = self.sql("SELECT system_identifier FROM pg_control_system()")
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError("Could not identify dedicated PostgreSQL cluster")
        return value
