import json
from datetime import datetime, timezone

from .files import digest
from .plan import name


def checkpoint_details(root, record):
    key, stage, checksum, pinned = record
    result = {"name": key, "stage": stage, "pinned": bool(pinned)}
    try:
        directory = root / "checkpoints" / name(key)
        manifest = directory / "manifest.json"
        if manifest.resolve() != manifest.absolute():
            return {**result, "error": "manifest-symlink"}
        if digest(manifest) != checksum:
            return {**result, "error": "manifest-checksum-mismatch"}
        value = json.loads(manifest.read_text())
        created = value.get("created_at")
        age = None
        if created is not None:
            age = max(
                0,
                (
                    datetime.now(timezone.utc) - datetime.fromisoformat(created)
                ).total_seconds(),
            )
        databases = {
            alias: database_details(directory, database)
            for alias, database in value["databases"].items()
        }
        return {
            **result,
            "created_at": created,
            "age_seconds": age,
            "archive_bytes": sum(
                database["archive_bytes"] for database in databases.values()
            ),
            "databases": databases,
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {**result, "error": "checkpoint-metadata-unavailable"}


def database_details(directory, database):
    archive = directory / name(database["archive"])
    if archive.resolve() != archive.absolute():
        raise ValueError("Archive symlink")
    rows = database["contents"]["rows"]
    return {
        "archive_bytes": archive.stat().st_size,
        "rows": rows,
        "object_count": rows.get("public.intermineobject"),
    }
