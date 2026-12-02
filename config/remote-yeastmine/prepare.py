"""Prepare a private copy of staged YeastMine sources for the isolated builder."""

import hashlib
import json
import re
import secrets
import shlex
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

STAGED = Path("/home/ec2-user/yeastmine-build/agr_intermine_builder/docker/yeastmine")
VERSION = "6.0.0-SNAPSHOT"
WRITE_DATABASES = {
    "production": "yeastmine_java21",
    "common-tgt-items": "yeastmine_java21_items",
    "userprofile-production": "yeastmine_java21_profile",
}


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            checksum.update(chunk)
    return checksum.hexdigest()


def read_environment(path):
    settings = {}
    for line in path.read_text().splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        words = shlex.split(value, comments=True)
        if len(words) > 1:
            raise ValueError("Invalid quoted environment setting: " + key)
        settings[key.strip()] = words[0] if words else ""
    return settings


def properties(settings, password):
    values = {}
    for alias, database in {**WRITE_DATABASES, "sgd": settings["SGD_DB_NAME"]}.items():
        prefix = "db." + alias
        values.update(
            {
                prefix + ".datasource.class": "com.zaxxer.hikari.HikariDataSource",
                prefix
                + ".datasource.dataSourceClassName": "org.postgresql.ds.PGSimpleDataSource",
                prefix + ".datasource.serverName": "database",
                prefix + ".datasource.port": "5432",
                prefix + ".datasource.databaseName": database,
                prefix + ".datasource.user": "experiment",
                prefix + ".datasource.password": password,
                prefix + ".datasource.maxConnections": "10",
                prefix + ".driver": "org.postgresql.Driver",
                prefix + ".platform": "PostgreSQL",
            }
        )
    for key, env_key in [
        ("serverName", "HOST"),
        ("port", "PORT"),
        ("user", "USER"),
        ("password", "PASSWORD"),
    ]:
        values["db.sgd.datasource." + key] = settings["SGD_DB_" + env_key]
    values["db.sgd.datasource.readOnly"] = "true"
    values["db.sgd.datasource.dataSource.options"] = (
        "-c default_transaction_read_only=on"
    )
    values.update(
        {
            "project.title": "Isolated Java 21 YeastMine",
            "project.releaseVersion": "java21-91bc36cb2e",
            "webapp.baseurl": "http://127.0.0.1:8080",
            "webapp.path": "yeastmine",
            "webapp.os.alias": "os.production",
            "superuser.account": "admin@local.test",
            "superuser.initialPassword": secrets.token_urlsafe(32),
            "os.query.max-time": "500000000",
        }
    )
    return values


def write_properties(path, values):
    def escape(value):
        return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")

    path.write_text(
        "".join(f"{key}={escape(value)}\n" for key, value in values.items())
    )
    path.chmod(0o600)


def migrate_projects(root):
    for name in ["yeastmine", "yeastmine-bio-sources"]:
        destination = root / name
        shutil.copytree(
            STAGED / "source" / name,
            destination,
            ignore=shutil.ignore_patterns(".git", ".gradle", "build", "*.log"),
        )
        for script in destination.rglob("build.gradle"):
            text = re.sub(r"\btestCompile\b", "testImplementation", script.read_text())
            text = re.sub(r"\bcompile\b", "api", text)
            script.write_text(text)
        (destination / "gradle.properties").write_text(
            f"systemProp.imVersion={VERSION}\nsystemProp.bioVersion={VERSION}\n"
            "org.gradle.jvmargs=-Xmx16g -XX:+HeapDumpOnOutOfMemoryError "
            "-XX:HeapDumpPath=/work/logs "
            "--add-opens=java.base/java.lang=ALL-UNNAMED "
            "--add-opens=java.base/java.util=ALL-UNNAMED "
            "--add-opens=java.base/java.io=ALL-UNNAMED\n"
            "org.gradle.daemon=false\norg.gradle.workers.max=2\n"
        )
    shutil.copy2(root / "config/mine.gradle", root / "yeastmine/build.gradle")
    shutil.copy2(
        root / "config/sources.gradle", root / "yeastmine-bio-sources/build.gradle"
    )
    (root / "yeastmine/settings.gradle").write_text(
        "rootProject.name = 'yeastmine'\ninclude ':dbmodel'\n"
    )
    libraries = list((root / "yeastmine/dbmodel/libs").glob("*.jar"))
    if libraries:
        raise ValueError("Bundled mine JARs require review before using InterMine 6")


def isolate_project(root):
    path = root / "yeastmine/project.xml"
    document = ET.parse(path)
    for node in document.findall(".//source") + document.findall(".//post-process"):
        node.set("version", VERSION)
    for node in document.findall(".//property"):
        location = node.get("location")
        if location:
            location = location.replace("/root/data/intermine", "/inputs/intermine")
            location = location.replace("/data/intermine", "/inputs/intermine")
            if location.startswith("/Users/"):
                raise ValueError("Mac path in staged project: " + location)
            node.set("location", location)
            if location.startswith("/inputs/"):
                local = root / "inputs" / location.removeprefix("/inputs/")
                if not local.exists():
                    raise FileNotFoundError(local)
    document.write(path, encoding="unicode")
    resources = root / "yeastmine/dbmodel/resources"
    for filename, core in [
        ("keyword_search.properties", "intermine-search"),
        ("objectstoresummary.config.properties", "intermine-autocomplete"),
    ]:
        target = resources / filename
        text = re.sub(
            r"(?m)^(\s*solrurl\s*=).*$",
            r"\1http://solr:8983/solr/" + core,
            target.read_text(),
        )
        target.write_text(text)


def prepare(root):
    if (root / "prepared.json").exists():
        raise FileExistsError("Existing prepared run preserved")
    settings = read_environment(STAGED / ".env")
    if settings.get("SGD_DB_HOST") != "www-rds-primary.yeastgenome.org":
        raise ValueError("Unexpected SGD source endpoint")
    settings.setdefault("SGD_DB_PORT", "5432")
    for name in ["logs", "home/.intermine", "checkpoints"]:
        (root / name).mkdir(parents=True, exist_ok=True)
    manifest = json.loads((root / "artifacts.json").read_text())
    for entry in manifest["files"]:
        if digest(root / "maven" / entry["path"]) != entry["sha256"]:
            raise ValueError("Artifact hash mismatch: " + entry["path"])
    migrate_projects(root)
    shutil.copytree(STAGED / "data/intermine", root / "inputs/intermine")
    isolate_project(root)
    password = secrets.token_urlsafe(32)
    (root / ".env").write_text("DATABASE_PASSWORD=" + password + "\n")
    (root / ".env").chmod(0o600)
    write_properties(
        root / "home/.intermine/yeastmine.properties", properties(settings, password)
    )
    provenance = {
        "commit": manifest["commit"],
        "source_database": "live SGD source; enforced read-only; not a frozen snapshot",
        "files": [
            {"path": str(p.relative_to(root)), "sha256": digest(p)}
            for directory in ["yeastmine", "yeastmine-bio-sources", "inputs"]
            for p in sorted((root / directory).rglob("*"))
            if p.is_file()
        ],
    }
    (root / "prepared.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print("Prepared isolated sources and inputs for " + manifest["commit"])


if __name__ == "__main__":
    prepare(Path(sys.argv[1]).resolve())
