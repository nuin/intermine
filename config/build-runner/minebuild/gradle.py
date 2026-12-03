import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from .plan import Plan, name

PACKAGE = Path(__file__).resolve().parent
ALIASES = {
    "mine": "production",
    "items": "common-tgt-items",
    "profile": "userprofile-production",
}


def validate_policy(policy):
    name(policy["mine_name"])
    if policy["version"] != "6.0.0-SNAPSHOT":
        raise ValueError("This adapter supports the Java 21 InterMine 6 snapshot")
    if policy["databases"] != list(ALIASES):
        raise ValueError("Gradle adapter requires mine, items and profile aliases")
    source_prefixes = tuple(
        "db." + name(alias) + "." for alias in policy["source_databases"]
    )
    for key, value in policy["properties"].items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", key):
            raise ValueError("Invalid property name")
        if key.startswith(
            ("db.", "os.", "osw.", "integration.")
        ) and not key.startswith(source_prefixes):
            raise ValueError("Connection/implementation property is reserved: " + key)
        if isinstance(value, dict):
            if set(value) != {"env"} or not isinstance(value["env"], str):
                raise ValueError("Secrets must reference one environment variable")
        elif not isinstance(value, str) or key.lower().endswith(
            ("password", "token", "secret")
        ):
            raise ValueError(
                "Secret property must use an environment reference: " + key
            )
    for alias in policy["source_databases"]:
        if alias in ALIASES.values():
            raise ValueError("Source database cannot replace a reserved write alias")


def check_locations(document, project, inputs):
    roots = [project.parent, *map(Path, inputs)]
    for prop in document.findall("./sources/source/property"):
        location = prop.get("location")
        if location:
            path = Path(location)
            if not path.is_absolute():
                path = project.parent / path
            if any(component.is_symlink() for component in (path, *path.parents)):
                raise ValueError("Source location contains a symlink: " + location)
            path = path.resolve()
            if not any(path == root or root in path.parents for root in roots):
                raise ValueError(
                    "Source location is outside fingerprinted inputs: " + location
                )


def source_stages(sources, policy, add):
    for source in sources:
        source_name = name(source.attrib["name"])
        declaration = policy["sources"][source_name]
        if declaration["kind"] not in ("items", "direct", "xml"):
            raise ValueError("Unsupported source kind: " + source_name)
        if declaration["kind"] == "direct" and declaration["live"]:
            raise ValueError(
                "Direct live-source loaders have no supported recovery contract"
            )
        aliases = [
            prop.get("value")
            for prop in source.findall("property")
            if prop.get("name") == "source.db.name"
        ]
        if aliases and (
            not declaration["live"]
            or any(alias not in policy["source_databases"] for alias in aliases)
        ):
            raise ValueError(
                "Live source database must be explicitly declared: " + source_name
            )
        actions = {
            "items": ("retrieve", "load"),
            "direct": ("load",),
            "xml": ("retrieve",),
        }[declaration["kind"]]
        for action in actions:
            add(
                action + "-" + source_name,
                [":dbmodel:integrate", "-Psource=" + source_name, "-Paction=" + action],
                declaration["live"] and action == "retrieve",
            )


def postprocess_stages(document, sources, policy, add):
    for process in document.findall("./post-processing/post-process"):
        process_name = name(process.attrib["name"])
        if process_name == "do-sources":
            for source in sources:
                source_name = source.attrib["name"]
                if policy["sources"][source_name]["postprocess"]:
                    add(
                        "source-post-" + source_name,
                        [
                            ":dbmodel:postProcess",
                            "-Pprocess=do-sources",
                            "-Psource=" + source_name,
                        ],
                    )
        elif policy["postprocesses"].get(
            process_name
        ) == "database" and process_name not in (
            "create-search-index",
            "create-autocomplete-index",
        ):
            add(
                "post-" + process_name,
                [":dbmodel:postProcess", "-Pprocess=" + process_name],
            )
        else:
            raise ValueError(
                "Unsupported or undeclared postprocess side effect: " + process_name
            )


def gradle_plan(project, policy):
    project = project.resolve()
    validate_policy(policy)
    for path in project.parent.rglob("*"):
        if path.is_dir() and path.name in ("build", ".gradle", ".git"):
            raise ValueError(
                "Use a clean immutable project snapshot without build/cache directories"
            )
    document = ET.parse(project)
    sources = document.findall("./sources/source")
    if {source.get("name") for source in sources} != set(policy["sources"]):
        raise ValueError("Every project source needs an exact side-effect declaration")
    check_locations(document, project, policy["inputs"])
    stages = []

    def add(label, arguments, live=False):
        stage = {
            "name": label,
            "effect": "database",
            "command": [
                sys.executable,
                str(PACKAGE / "gradle_step.py"),
                str(project),
                json.dumps(policy, sort_keys=True),
                *arguments,
            ],
        }
        if live:
            stage["live"] = True
        stages.append(stage)

    add("build-model", [":dbmodel:buildDB"])
    add("create-profile", [":dbmodel:createUserDB"])
    source_stages(sources, policy, add)
    postprocess_stages(document, sources, policy, add)
    add("validate", ["validate"])
    runtime = policy["runtime"]
    inputs = [
        str(project.parent),
        *policy["inputs"],
        runtime["repository"],
        runtime["cache"],
        runtime["java_home"],
        str(Path(runtime["gradle"]).parent.parent),
    ]
    inputs.extend(
        str(path) for pattern in ("*.py", "*.gradle") for path in PACKAGE.glob(pattern)
    )
    inputs.append(str(PACKAGE.parents[1] / "gradle/runtime-dependencies.gradle"))
    result = {
        "version": 1,
        "target": policy["target"],
        "databases": list(ALIASES),
        "storage": policy["storage"],
        "inputs": sorted(set(inputs)),
        "stages": stages,
        "gradle_properties": policy,
    }
    Plan(result)
    return result


def mine_properties(policy, mapping):
    validate_policy(policy)
    values = {
        key: os.environ[value["env"]] if isinstance(value, dict) else value
        for key, value in policy["properties"].items()
    }
    for role, alias in ALIASES.items():
        prefix = "db." + alias
        values.update(
            {
                prefix + ".datasource.class": "com.zaxxer.hikari.HikariDataSource",
                prefix
                + ".datasource.dataSourceClassName": "org.postgresql.ds.PGSimpleDataSource",
                prefix + ".datasource.serverName": policy["target"]["host"],
                prefix + ".datasource.port": str(policy["target"]["port"]),
                prefix + ".datasource.databaseName": mapping[role],
                prefix + ".datasource.user": policy["target"]["user"],
                prefix + ".datasource.password": os.environ["PGPASSWORD"],
                prefix + ".datasource.maxConnections": "10",
                prefix + ".driver": "org.postgresql.Driver",
                prefix + ".platform": "PostgreSQL",
            }
        )
    for alias in policy["source_databases"]:
        prefix = "db." + alias
        values[prefix + ".datasource.readOnly"] = "true"
        values[prefix + ".datasource.dataSource.options"] = (
            "-c default_transaction_read_only=on"
        )
    return values
