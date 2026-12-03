import shutil


class Storage:
    def __init__(self, root, limits):
        self.root = root
        self.limits = limits

    def used(self):
        return sum(
            path.stat().st_size
            for path in self.root.rglob("*")
            if path.is_file() and not path.is_symlink()
        )

    def check(self, database_bytes=0, additional_bytes=0):
        required = additional_bytes + self.limits["reserve_bytes"]
        if self.used() + database_bytes + required > self.limits["budget_bytes"]:
            raise RuntimeError(
                "Build storage budget cannot accommodate checkpoint/recovery"
            )
        if shutil.disk_usage(self.root).free < required:
            raise RuntimeError("Insufficient free disk for checkpoint/recovery")
