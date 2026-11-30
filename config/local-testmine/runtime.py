"""Package built InterMine artifacts with the restored biological model."""

import hashlib
import json
import re
import secrets
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import cdn
from local_env import read_settings

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).resolve().parent
STATE = ROOT / "intermine/build/yeastmine-test"
VERSION = "6.0.0-SNAPSHOT"
TOMCAT_SHA512 = (
    "cfe11a042e5c3acc02ca4715ef80f3de599980e46729556be08e2a4078a61c9fed"
    "625cc804b1660b3bdae43f0aa75090cd72cde3e934405234a4fa52624020bc"
)


def validate_tomcat(path):
    if hashlib.sha512(path.read_bytes()).hexdigest() != TOMCAT_SHA512:
        raise ValueError("Tomcat archive differs from the published 9.0.124 checksum")


def admin_password(path):
    if path.exists():
        return ET.parse(path).getroot().find("userprofile").attrib["password"]
    return secrets.token_urlsafe(32)


def validate_model(path):
    model = ET.parse(path).getroot()
    if (
        model.tag != "model"
        or model.get("name") != "genomic"
        or model.get("package") != "org.intermine.model.bio"
        or not model.findall("class")
    ):
        raise ValueError("Expected the restored genomic biological model")


def validate_database_model(path, database_model):
    if path.read_text().strip() != database_model.strip():
        raise ValueError("Prepared model differs from the current database model")


def validate_model_classes(model_path, classes):
    model = ET.parse(model_path).getroot()
    expected = {
        entry.attrib["name"].rsplit(".", 1)[-1] + ".class"
        for entry in model.findall("class")
    }
    expected.update(
        entry.attrib["name"].rsplit(".", 1)[-1] + "Shadow.class"
        for entry in model.findall("class")
        if entry.get("is-interface") == "true"
    )
    actual = {
        path.name for path in (classes / "org/intermine/model/bio").glob("*.class")
    }
    if actual != expected:
        raise ValueError(
            "Generated model classes differ from the stored model: "
            + str(sorted(actual ^ expected))
        )


def local_properties(password, admin_password):
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", p) for p in [password, admin_password]):
        raise ValueError("Invalid local password characters")
    properties = []
    for alias, database in [
        ("production", "yeastmine_test"),
        ("userprofile-production", "yeastmine_test_profile"),
    ]:
        for key, value in {
            "serverName": "database",
            "databaseName": database,
            "user": "testmine",
            "password": password,
        }.items():
            properties.append(f"db.{alias}.datasource.{key}={value}")
    properties.extend(
        [
            "project.title=Local YeastMine",
            "project.subtitle=October 7 2026 rc4 snapshot for testing",
            "project.releaseVersion=R64_5_1_rc4-local-2026-10-07",
            "project.sitePrefix=http://127.0.0.1:8096",
            "project.standalone=true",
            "webapp.baseurl=http://127.0.0.1:8096",
            "webapp.path=yeastmine",
            "webapp.logdir=/tmp",
            "webapp.os.alias=os.production",
            "webapp.userprofile.os.alias=osw.userprofile-production",
            "superuser.account=admin@local.test",
            "superuser.initialPassword=" + admin_password,
            "mail.host=127.0.0.1",
            "feedback.destination=nobody@local.test",
        ]
    )
    return "\n".join(properties) + "\n"


def copy_web_content(archive, destination):
    with ZipFile(archive) as source:
        for item in source.infolist():
            if item.is_dir() or item.filename.startswith("WEB-INF/lib/"):
                continue
            target = destination / item.filename
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError("Unsafe WAR entry: " + item.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read(item))


def copy_libraries(archive, destination):
    with ZipFile(archive) as source:
        for name in source.namelist():
            if not name.startswith("WEB-INF/lib/") or not name.endswith(".jar"):
                continue
            filename = Path(name).name
            if filename != "dbmodel.jar":
                (destination / filename).write_bytes(source.read(name))


def prepare():
    validate_model(STATE / "model/genomic_model.xml")
    validate_tomcat(STATE / "input/tomcat-9.0.124.zip")
    artifacts = [
        ROOT / f"intermine/webapp/build/libs/intermine-webapp-{VERSION}.war",
        ROOT / "testmine/webapp/build/libs/webapp.war",
    ]
    for artifact in artifacts + [
        STATE / "model" / name
        for name in ["genomic_keyDefs.properties", "objectstoresummary.properties"]
    ]:
        if not artifact.is_file():
            raise FileNotFoundError(
                "Build the required artifact first: " + str(artifact)
            )
    env = read_settings(STATE)
    password = admin_password(STATE / "model/admin-profile.xml")
    properties = local_properties(env["TESTMINE_DB_PASSWORD"], password)
    destination = STATE / "deploy/yeastmine"
    destination.mkdir()  # Refuse to overwrite a running or partially built application.
    copy_web_content(artifacts[0], destination)
    cdn.install(STATE / "input" / cdn.ARCHIVE, destination / "cdn")
    cdn.verify_references(
        (destination / "WEB-INF/global.web.properties").read_text(), destination / "cdn"
    )
    libraries = destination / "WEB-INF/lib"
    libraries.mkdir(exist_ok=True)
    copy_libraries(artifacts[1], libraries)
    classes = destination / "WEB-INF/classes"
    for filename in ["genomic_model.xml", "genomic_keyDefs.properties"]:
        shutil.copy2(STATE / "model" / filename, classes)
    shutil.copy2(
        ROOT
        / "intermine/resources/src/main/resources/default.intermine.production.properties",
        classes / "default.intermine.properties",
    )
    (classes / "intermine.properties").write_text(properties)
    (classes / "intermine.properties").chmod(0o600)
    (destination / "WEB-INF/web.properties").write_text(
        (CONFIG / "resources/web.properties").read_text() + "\n" + properties
    )
    (destination / "WEB-INF/web.properties").chmod(0o600)
    shutil.copy2(STATE / "model/objectstoresummary.properties", destination / "WEB-INF")
    shutil.copy2(CONFIG / "resources/webconfig-model.xml", destination / "WEB-INF")
    shutil.copy2(
        CONFIG / "resources/classDescriptions.properties", destination / "WEB-INF"
    )
    shutil.copy2(CONFIG / "resources/bag-queries.xml", destination / "WEB-INF")
    for filename in [
        "class_keys.properties",
        "extraBag.properties",
        "keyword_search.properties",
        "objectstoresummary.config.properties",
        "log4j.properties",
    ]:
        shutil.copy2(CONFIG / "resources" / filename, classes)
    (STATE / "model/admin-profile.xml").write_text(
        '<userprofiles><userprofile username="admin@local.test" superUser="true" '
        f'password="{password}" localAccount="true">'
        "<bags/><queries/><template-queries/><preferences/>"
        "</userprofile></userprofiles>\n"
    )
    (STATE / "model/admin-profile.xml").chmod(0o600)
    manifest = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in artifacts + [STATE / "input" / cdn.ARCHIVE]
    }
    (STATE / "evidence/runtime-inputs.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )


def package_war():
    application = STATE / "deploy/yeastmine"
    with ZipFile(STATE / "deploy/yeastmine.war", "w", ZIP_DEFLATED) as output:
        for path in sorted(application.rglob("*")):
            if path.is_file():
                output.write(path, path.relative_to(application))
