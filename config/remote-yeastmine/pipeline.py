"""Run fresh ingestion and postprocessing against the private PostgreSQL service."""

import datetime
import json
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path("/work")
DATABASES = ["yeastmine_java21", "yeastmine_java21_items", "yeastmine_java21_profile"]


def status(state, step, **details):
    record = {
        "state": state,
        "step": step,
        "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **details,
    }
    temporary = ROOT / "status.tmp"
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(ROOT / "status.json")
    print(json.dumps(record), flush=True)


def sql(query, database="postgres"):
    if database not in DATABASES + ["postgres"]:
        raise ValueError("Unexpected database")
    return subprocess.run(
        [
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            "database",
            "-U",
            "experiment",
            "-d",
            database,
            "-Atq",
            "-c",
            query,
        ],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()


def gradle(directory, label, *arguments):
    status("RUNNING", label)
    started = time.monotonic()
    with (ROOT / "logs" / (label + ".log")).open("x") as log:
        subprocess.run(
            [
                "gradle",
                "--no-daemon",
                "--max-workers=2",
                "--console=plain",
                "-p",
                str(ROOT / directory),
                *arguments,
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    record = {"stage": label, "seconds": time.monotonic() - started}
    if label.startswith(("load-", "post-")):
        record["objects"] = int(
            sql("SELECT count(*) FROM intermineobject", DATABASES[0])
        )
    with (ROOT / "timings.jsonl").open("a") as output:
        output.write(json.dumps(record) + "\n")
    print(json.dumps(record), flush=True)


def checkpoint():
    status("RUNNING", "checkpoint-before-child-features")
    subprocess.run(
        [
            "pg_dump",
            "-h",
            "database",
            "-U",
            "experiment",
            "-Fc",
            "-f",
            str(ROOT / "checkpoints/before-child-features.dump"),
            DATABASES[0],
        ],
        check=True,
    )


def run():
    if os.environ.get("PGPASSWORD") is None:
        raise ValueError("Missing private database credential")
    gradle(
        "yeastmine-bio-sources",
        "compile-converters",
        "-Dorg.gradle.jvmargs=-Xmx4g",
        "publishMavenJavaPublicationToBuildRepository",
    )
    for database in DATABASES:
        sql("CREATE DATABASE " + database)
    sql("CREATE EXTENSION pg_stat_statements", DATABASES[0])
    gradle(
        "yeastmine", "build-model", "-Dorg.gradle.jvmargs=-Xmx4g", ":dbmodel:buildDB"
    )
    project = ET.parse(ROOT / "yeastmine/project.xml")
    for source in project.findall("./sources/source"):
        name = source.attrib["name"]
        for action in ["retrieve", "load"]:
            gradle(
                "yeastmine",
                action + "-" + name,
                ":dbmodel:integrate",
                "-Psource=" + name,
                "-Paction=" + action,
            )
    for process in project.findall("./post-processing/post-process"):
        name = process.attrib["name"]
        if name == "populate-child-features":
            checkpoint()
        gradle("yeastmine", "post-" + name, ":dbmodel:postProcess", "-Pprocess=" + name)
    counts = {
        table: int(sql("SELECT count(*) FROM " + table, DATABASES[0]))
        for table in ["gene", "protein", "publication", "childfeaturessequencefeature"]
    }
    (ROOT / "counts.json").write_text(json.dumps(counts, indent=2) + "\n")
    status(
        "COMPLETE",
        "fresh-database-build",
        counts=counts,
        scope="Data ingestion and configured postprocessing; no WAR or deployment",
    )


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        current = (
            json.loads((ROOT / "status.json").read_text())
            if (ROOT / "status.json").exists()
            else {}
        )
        status(
            "FAILED", current.get("step", "initialization"), error=type(error).__name__
        )
        raise
