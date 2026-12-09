import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.locks import locked
from minebuild.process import Execution, interruptible, run_command

root = Path(sys.argv[1])
try:
    with locked([root / "lock"]) as descriptors, interruptible():
        execution = Execution(root, dict(os.environ), descriptors, lambda: None, 60)
        run_command([sys.executable, sys.argv[2]], execution, "stage")
except InterruptedError:
    raise SystemExit(130)
