"""Build the real engine and run the Go and Python suites on either OS."""

import os
import sys

from check_contract import ROOT, run


def main() -> None:
    run(sys.executable, "tools/build.py")
    run("go", "test", "./...", cwd=ROOT / "engine")
    run("go", "vet", "./...", cwd=ROOT / "engine")
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    run(sys.executable, "-m", "mypy", "--strict", "--follow-imports=silent",
        "src/payout_rehearsal/application.py", "src/payout_rehearsal/adapters/storage.py",
        "src/payout_rehearsal/presentation/report.py")
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v", env=env)


if __name__ == "__main__":
    main()
