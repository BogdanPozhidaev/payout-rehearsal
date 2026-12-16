"""Generate bindings into ignored directories and build the local Go engine."""

import os
from pathlib import Path
import sys

import grpc_tools

from check_contract import GO_PACKAGES, ROOT, SCHEMA, run


def main() -> None:
    bin_dir = ROOT / ".build" / "bin"
    python_out = ROOT / "src"
    engine = ROOT / "engine"
    for directory in (bin_dir, python_out):
        directory.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GOBIN=str(bin_dir))
    extension = ".exe" if os.name == "nt" else ""
    for package in GO_PACKAGES:
        run("go", "install", package, env=env)
    include_dir = Path(grpc_tools.__file__).parent / "_proto"
    module = "github.com/BogdanPozhidaev/payout-rehearsal/engine"
    run(
        sys.executable, "-m", "grpc_tools.protoc",
        f"-I{ROOT / 'contracts'}", f"-I{include_dir}",
        f"--python_out={python_out}", f"--pyi_out={python_out}",
        f"--grpc_python_out={python_out}", f"--go_out={engine}",
        f"--go_opt=module={module}", f"--go-grpc_out={engine}",
        f"--go-grpc_opt=module={module}",
        f"--plugin=protoc-gen-go={bin_dir / ('protoc-gen-go' + extension)}",
        f"--plugin=protoc-gen-go-grpc={bin_dir / ('protoc-gen-go-grpc' + extension)}",
        SCHEMA, env=env,
    )
    run("go", "build", "-mod=readonly", "-o",
        str(bin_dir / ("rehearsal-engine" + extension)), "./cmd/rehearsal-engine", cwd=engine)


if __name__ == "__main__":
    main()
