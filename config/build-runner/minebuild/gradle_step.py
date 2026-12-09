import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.files import atomic_write, encoded
from minebuild.gradle import PACKAGE
from minebuild.plan import name
from minebuild.postgres import Postgres, identifier
from minebuild.process import interruptible
from minebuild.process_scope import cleanup_signals


def validate(policy, mapping):
    database = Postgres(policy["target"])
    counts = {}
    for table, minimum in policy.get("minimum_counts", {"intermineobject": 1}).items():
        name(table)
        count = int(
            database.sql("SELECT count(*) FROM " + identifier(table), mapping["mine"])
        )
        if count < minimum:
            raise ValueError("Validation count below required minimum: " + table)
        counts[table] = count
    atomic_write(Path(os.environ["MINE_BUILD_OUTPUT"]) / "counts.json", encoded(counts))


def execute(project, policy, arguments, directory):
    workspace = directory / "project"
    shutil.copytree(project.parent, workspace)
    shutil.copyfile(PACKAGE / "adapter.gradle", workspace / "build.gradle")
    shutil.copyfile(
        PACKAGE.parents[1] / "gradle/runtime-dependencies.gradle",
        workspace / "runtime-dependencies.gradle",
    )
    (workspace / "settings.gradle").write_text(
        "rootProject.name = '" + name(policy["mine_name"]) + "'\ninclude ':dbmodel'\n"
    )
    cache = directory / "gradle-cache"
    seed = Path(policy["runtime"]["cache"])

    def ignore_registry(directory, entries):
        return ["daemon"] if Path(directory) == seed else []

    shutil.copytree(seed, cache, ignore=ignore_registry)
    properties = directory / (policy["mine_name"] + ".properties")
    mine_properties_path = os.environ["MINE_BUILD_PROPERTIES"]
    if not Path(mine_properties_path).is_file():
        raise ValueError("Generation properties are missing")
    shutil.copyfile(mine_properties_path, properties)
    environment = {
        **os.environ,
        "JAVA_HOME": policy["runtime"]["java_home"],
        "GRADLE_USER_HOME": str(cache),
        "MINE_BUILD_PROPERTIES": str(properties),
        "MINE_BUILD_NAME": policy["mine_name"],
        "MINE_BUILD_REPOSITORY": policy["runtime"]["repository"],
    }
    run_gradle(policy, arguments, workspace, environment)


def run_gradle(policy, arguments, workspace, environment):
    gradle = [
        policy["runtime"]["gradle"],
        "--gradle-user-home",
        environment["GRADLE_USER_HOME"],
    ]
    try:
        subprocess.run(
            [
                *gradle,
                "--offline",
                "--no-daemon",
                "--no-build-cache",
                "--max-workers=2",
                "--console=plain",
                "--stacktrace",
                "-DimVersion=" + policy["version"],
                "-DbioVersion=" + policy["version"],
                "-p",
                str(workspace),
                *arguments,
            ],
            cwd=workspace,
            env=environment,
            check=True,
        )
    finally:
        with cleanup_signals():
            subprocess.run(
                [*gradle, "--stop"],
                cwd=workspace,
                env=environment,
                check=True,
                timeout=10,
            )


def main():
    project, policy = Path(sys.argv[1]), json.loads(sys.argv[2])
    arguments = sys.argv[3:]
    mapping = json.loads(os.environ["MINE_BUILD_DATABASES"])
    if arguments == ["validate"]:
        validate(policy, mapping)
    else:
        temporary = Path(tempfile.mkdtemp(prefix="gradle-", dir=Path.cwd()))
        with interruptible():
            execute(project, policy, arguments, temporary)


if __name__ == "__main__":
    main()
