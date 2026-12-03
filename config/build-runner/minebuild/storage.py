import shutil


class Storage:
    def __init__(self, root, limits):
        self.root = root
        self.limits = limits
        self.database_bytes = 0
        self.filesystems = [root]

    def used(self):
        return sum(
            path.stat().st_size
            for path in self.root.rglob("*")
            if path.is_file() and not path.is_symlink()
        )

    def check(self, database_bytes=None, additional_bytes=0):
        if database_bytes is not None:
            self.database_bytes = database_bytes
        required = additional_bytes + self.limits["reserve_bytes"]
        if self.used() + self.database_bytes + required > self.limits["budget_bytes"]:
            raise RuntimeError(
                "Build storage budget cannot accommodate checkpoint/recovery"
            )
        for filesystem in self.filesystems:
            if shutil.disk_usage(filesystem).free < required:
                raise RuntimeError(
                    "Insufficient free disk for checkpoint/recovery: " + str(filesystem)
                )
