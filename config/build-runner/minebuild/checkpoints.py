import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .files import (
    atomic_write,
    digest,
    encoded,
    fsync_directory,
    inventory,
    sync_inventory,
)
from .gradle import mine_properties
from .plan import name
from .postgres import OwnershipError
from .properties import encode_properties
from .storage import Storage


class Checkpoints:
    def __init__(self, root, plan, journal, database):
        self.root, self.plan, self.journal, self.database = (
            root,
            plan,
            journal,
            database,
        )
        self.directory = root / "checkpoints"
        self.directory.mkdir(exist_ok=True)
        (root / "generations").mkdir(exist_ok=True)
        self.storage = Storage(root, plan.value["storage"])
        directory = Path(database.sql("SHOW data_directory"))
        if not directory.is_dir():
            raise ValueError(
                "Mount the dedicated PostgreSQL data filesystem at "
                + str(directory)
                + " to monitor recovery space"
            )
        self.storage.filesystems.append(directory)

    @property
    def run_id(self):
        return self.journal.snapshot()["run_id"]

    def capacity(self, mapping, copies=2):
        databases = set(self.journal.quarantines())
        for _, value in self.journal.generations():
            databases.update(value.values())
        existing = self.database.size({value: value for value in databases})
        self.storage.check(existing, self.database.size(mapping) * copies)

    def create_generation(self):
        key = "g" + uuid.uuid4().hex[:16]
        mapping = {
            alias: "mb_" + self.run_id[:16] + "_" + key + "_" + alias
            for alias in self.plan.value["databases"]
        }
        self.journal.generation(key, mapping)
        directory = self.root / "generations" / key
        directory.mkdir(mode=0o700)
        atomic_write(directory / "databases.json", encoded(mapping))
        if "gradle_properties" in self.plan.value:
            atomic_write(
                directory / "mine.properties",
                encode_properties(
                    mine_properties(self.plan.value["gradle_properties"], mapping)
                ),
            )
        for database in mapping.values():
            self.database.create(database, self.run_id)
        return mapping

    def publish(self, mapping):
        key = next(key for key, value in self.journal.generations() if value == mapping)
        temporary = self.root / (".current-" + uuid.uuid4().hex)
        temporary.symlink_to("generations/" + key, target_is_directory=True)
        os.replace(temporary, self.root / "current")
        fsync_directory(self.root)

    def capture(self, stage, mapping):
        self.database.quiescent(mapping)
        self.capacity(mapping)
        key = "c" + uuid.uuid4().hex
        temporary = self.directory / (".capture-" + key)
        temporary.mkdir(mode=0o700)
        started = time.monotonic()
        manifest = {
            "version": 1,
            "run_id": self.run_id,
            "stage": stage,
            "fingerprint": self.journal.snapshot()["fingerprint"],
            "databases": {},
        }
        manifest.update(self.completed_outputs())
        snapshot = self.journal.snapshot()
        if snapshot.get("attempt") and snapshot.get("stage") == stage:
            output = str(self.root / "attempts" / snapshot["attempt"] / "output")
            manifest["output_roots"].append(output)
            manifest["outputs"].update(sync_inventory([output]))
        for alias, database in mapping.items():
            self.database.assert_owned(database, self.run_id)
            path = temporary / (alias + ".dump")
            contents = self.database.inspect(database)
            self.database.dump(database, path)
            manifest["databases"][alias] = {
                "archive": path.name,
                "checksum": digest(path),
                "contents": contents,
            }
        manifest["capture_seconds"] = time.monotonic() - started
        manifest["created_at"] = datetime.now(timezone.utc).isoformat()
        self.verify_outputs(manifest)
        atomic_write(temporary / "manifest.json", encoded(manifest))
        checksum = digest(temporary / "manifest.json")
        self.database.quiescent(mapping)
        os.replace(temporary, self.directory / key)
        fsync_directory(self.directory)
        return key, checksum

    def completed_outputs(self):
        snapshot = self.journal.snapshot()
        if snapshot["checkpoint"] is None:
            return {"output_roots": [], "outputs": {}}
        manifest = self.read_manifest(snapshot["checkpoint"], snapshot["manifest_hash"])
        self.verify_outputs(manifest)
        return {key: manifest[key] for key in ("output_roots", "outputs")}

    def read_manifest(self, key, checksum):
        directory = self.directory / name(key)
        if digest(directory / "manifest.json") != checksum:
            raise ValueError("Checkpoint manifest checksum mismatch")
        manifest = json.loads((directory / "manifest.json").read_text())
        if (
            manifest["run_id"] != self.run_id
            or manifest["fingerprint"] != self.journal.snapshot()["fingerprint"]
        ):
            raise ValueError("Checkpoint belongs to another run or input version")
        if set(manifest["databases"]) != set(self.plan.value["databases"]):
            raise ValueError("Checkpoint database set mismatch")
        return manifest

    @staticmethod
    def verify_outputs(manifest):
        try:
            if inventory(manifest["output_roots"]) != manifest["outputs"]:
                raise ValueError("Completed output files changed")
        except (OSError, ValueError) as error:
            raise ValueError("Completed stage output is missing or changed") from error

    def verify(self, key, checksum):
        directory = self.directory / name(key)
        manifest = self.read_manifest(key, checksum)
        self.verify_outputs(manifest)
        for alias, entry in manifest["databases"].items():
            if (
                entry["archive"] != alias + ".dump"
                or digest(directory / entry["archive"]) != entry["checksum"]
            ):
                raise ValueError("Checkpoint archive checksum mismatch: " + alias)
            self.database.execute(
                "pg_restore", ["--list", str(directory / entry["archive"])]
            )
        return manifest

    def recovery_checkpoint(self, key, checksum):
        try:
            return self.verify(key, checksum)
        except (ValueError, OSError, RuntimeError) as error:
            choices = []
            for candidate, stage, candidate_hash, _ in self.journal.checkpoints():
                if candidate == key:
                    continue
                try:
                    self.verify(candidate, candidate_hash)
                    choices.append({"checkpoint": candidate, "stage": stage})
                except (ValueError, OSError, RuntimeError):
                    continue
            raise ValueError(
                str(error) + "; intact checkpoint choices: " + json.dumps(choices)
            ) from error

    def restore(self, key, checksum):
        manifest = self.verify(key, checksum)
        for _, mapping in self.journal.generations():
            self.database.quiescent(mapping)
            self.capacity(mapping, 1)
        mapping = self.create_generation()
        for alias, entry in manifest["databases"].items():
            self.database.restore(
                mapping[alias], self.directory / key / entry["archive"]
            )
            if self.database.inspect(mapping[alias]) != entry["contents"]:
                raise ValueError("Restored database validation failed: " + alias)
        return mapping

    def prune(self):
        checkpoints = self.journal.checkpoints()
        protected = {row[0] for row in checkpoints[-2:]}
        protected.add(self.journal.snapshot()["checkpoint"])
        for key, _, _, pinned in checkpoints:
            if key not in protected and not pinned:
                self.journal.forget_checkpoint(key)
                shutil.rmtree(self.directory / name(key))
        self.discard_orphans()

    def discard_orphans(self):
        registered = {row[0] for row in self.journal.checkpoints()}
        for path in self.directory.iterdir():
            if path.name not in registered and re.fullmatch(
                r"(?:\.capture-)?c[0-9a-f]{32}", path.name
            ):
                shutil.rmtree(path)
        fsync_directory(self.directory)

    def cleanup_generations(self, keep):
        for key, mapping in self.journal.generations():
            if mapping != keep:
                for database in mapping.values():
                    try:
                        self.database.drop(database, self.run_id)
                    except OwnershipError as error:
                        self.journal.quarantine(database, str(error))
                directory = self.root / "generations" / name(key)
                if directory.exists():
                    shutil.rmtree(directory)
                fsync_directory(directory.parent)
                self.journal.forget_generation(key)
