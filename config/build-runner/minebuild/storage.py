import shutil
import stat


class Storage:
    def __init__(self, root, limits):
        self.root = root
        self.limits = limits
        self.database_bytes = 0
        self.filesystems = [root]

    def used(self):
        size = 0
        for path in self.root.rglob("*"):
            try:
                metadata = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(metadata.st_mode):
                size += metadata.st_size
        return size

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
