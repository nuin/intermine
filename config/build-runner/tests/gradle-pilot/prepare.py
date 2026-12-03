"""Build a deterministic GFF fixture from cached Java 21 artifacts, without live sources."""

import json
import os
import shutil
import sys
from pathlib import Path

RUNNER = Path("/pilot/code/config/build-runner")
sys.path.insert(0, str(RUNNER))
from minebuild.files import atomic_write, encoded
from minebuild.gradle import gradle_plan


def copy_toolchains(inputs):
    toolchains = [
        ("jdk", Path(os.environ["JAVA_HOME"])),
        ("gradle", Path(shutil.which("gradle")).resolve().parent.parent),
        ("maven", Path("/seed/maven")),
        ("cache", Path("/seed/cache")),
    ]
    for name, source in toolchains:
        if not (inputs / name).exists():
            shutil.copytree(source, inputs / name, symlinks=False)


def prepare(count, label, cache_name="cache"):
    root = Path("/pilot")
    inputs = root / "inputs"
    inputs.mkdir(exist_ok=True)
    copy_toolchains(inputs)
    fixture = inputs / label
    fixture.mkdir()
    mine = fixture / "mine"
    (mine / "dbmodel").mkdir(parents=True)
    shutil.copytree("/seed/dbmodel/resources", mine / "dbmodel/resources")
    (mine / "dbmodel/resources/genomic_priorities.properties").write_text(
        "Gene = gff\n"
    )
    (mine / "dbmodel/resources/log4j.properties").write_text(
        "log4j.rootLogger=WARN, console\n"
        "log4j.appender.console=org.apache.log4j.ConsoleAppender\n"
        "log4j.appender.console.layout=org.apache.log4j.PatternLayout\n"
        "log4j.appender.console.layout.ConversionPattern=%d{ISO8601} %-5p %c - %m%n\n"
        "log4j.logger.org.intermine.dataloader.ObjectStoreDataLoader=INFO\n"
    )
    shutil.copyfile("/seed/dbmodel/build.gradle", mine / "dbmodel/build.gradle")
    (mine / "gradle.properties").write_text(
        "org.gradle.jvmargs=-Xmx4g --add-opens=java.base/java.lang=ALL-UNNAMED --add-opens=java.base/java.util=ALL-UNNAMED --add-opens=java.base/java.io=ALL-UNNAMED\n"
        f"systemProp.log4j.configuration={(mine / 'dbmodel/resources/log4j.properties').as_uri()}\n"
        "systemProp.log4j.ignoreTCL=true\n"
    )
    data = fixture / "data"
    data.mkdir()
    with (data / "genes.gff3").open("w") as output:
        output.write("##gff-version 3\n")
        for index in range(1, count + 1):
            output.write(
                f"chrI\tfixture\tgene\t{index * 100}\t{index * 100 + 49}\t.\t+\t.\tID=G{index:07d};Name=G{index:07d}\n"
            )
    project = mine / "project.xml"
    project.write_text(f'''<project type="bio">
  <property name="target.model" value="genomic" />
  <property name="common.os.prefix" value="common" />
  <sources><source name="gff" type="gff" version="6.0.0-SNAPSHOT">
    <property name="src.data.dir" location="{data}" />
    <property name="gff3.taxonId" value="4932" />
    <property name="gff3.dataSourceName" value="Recovery fixture" />
    <property name="gff3.seqClsName" value="Chromosome" />
    <property name="gff3.dataSetTitle" value="Recovery fixture" />
  </source></sources>
  <post-processing><post-process name="create-references" version="6.0.0-SNAPSHOT" /></post-processing>
</project>\n''')
    policy = {
        "mine_name": "yeastmine",
        "version": "6.0.0-SNAPSHOT",
        "target": {"host": "database", "port": 5432, "user": "experiment"},
        "databases": ["mine", "items", "profile"],
        "inputs": [str(data)],
        "storage": {"reserve_bytes": 2 * 1024**3, "budget_bytes": 35 * 1024**3},
        "runtime": {
            "gradle": str(inputs / "gradle/bin/gradle"),
            "java_home": str(inputs / "jdk"),
            "repository": str(inputs / "maven"),
            "cache": str(inputs / cache_name),
        },
        "sources": {"gff": {"kind": "items", "live": False, "postprocess": False}},
        "postprocesses": {"create-references": "database"},
        "source_databases": [],
        "properties": {
            "project.title": "Recovery fixture",
            "project.releaseVersion": label,
            "webapp.baseurl": "http://127.0.0.1",
            "webapp.path": "fixture",
            "webapp.os.alias": "os.production",
        },
        "minimum_counts": {"gene": count, "intermineobject": count * 2},
    }
    atomic_write(root / (label + "-policy.json"), encoded(policy))
    atomic_write(root / (label + "-plan.json"), encoded(gradle_plan(project, policy)))
    print(
        json.dumps(
            {
                "fixture": label,
                "genes": count,
                "sources": "local deterministic GFF only",
            }
        )
    )


if __name__ == "__main__":
    prepare(
        int(sys.argv[1]), sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "cache"
    )
