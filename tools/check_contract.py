"""Check both generated gRPC bindings without starting a service."""

import importlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import grpc_tools


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "rehearsal/v1/rehearsal.proto"
GO_PACKAGES = (
    "google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.10",
    "google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.5.1",
)


def run(*arguments: str, cwd: Path = ROOT, env=None) -> None:
    subprocess.run(arguments, cwd=cwd, env=env, check=True)


def check_python_bindings(output: Path) -> None:
    sys.path.insert(0, str(output))
    messages = importlib.import_module("rehearsal.v1.rehearsal_pb2")
    bindings = importlib.import_module("rehearsal.v1.rehearsal_pb2_grpc")
    request = messages.RunRequest(request_id="design-smoke", contract_revision=1)
    request.spec.simulation.baseline_policy_version = "synthetic-baseline-v1"
    request.spec.simulation.candidate_policy_version = "synthetic-candidate-v1"
    outcome = request.expected_outcomes.add()
    outcome.payout_intent_id.value = "synthetic-001"
    outcome.net_paid.currency = "RUB"
    outcome.net_paid.minor_units = 0

    decoded = messages.RunRequest.FromString(request.SerializeToString())
    assert decoded == request
    assert decoded.spec.WhichOneof("mode") == "simulation"
    assert decoded.expected_outcomes[0].net_paid.HasField("minor_units")
    assert not messages.Money().HasField("minor_units")

    service = messages.DESCRIPTOR.services_by_name["RehearsalService"]
    method = service.methods_by_name["Run"]
    assert method.input_type is messages.RunRequest.DESCRIPTOR
    assert method.output_type is messages.RunResponse.DESCRIPTOR
    assert not method.client_streaming and not method.server_streaming
    assert bindings.RehearsalServiceStub
    assert (output / "rehearsal" / "v1" / "rehearsal_pb2.pyi").is_file()


def main() -> None:
    work_dir = ROOT / ".build"
    bin_dir = work_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GOBIN=str(bin_dir))
    extension = ".exe" if os.name == "nt" else ""
    for package in GO_PACKAGES:
        run("go", "install", package, env=env)

    with tempfile.TemporaryDirectory(prefix="contract-", dir=work_dir) as temporary:
        temporary_dir = Path(temporary)
        python_output = temporary_dir / "python"
        go_output = temporary_dir / "go"
        python_output.mkdir()
        go_output.mkdir()
        include_dir = Path(grpc_tools.__file__).parent / "_proto"
        run(
            sys.executable, "-m", "grpc_tools.protoc",
            f"-I{ROOT / 'contracts'}", f"-I{include_dir}",
            f"--python_out={python_output}", f"--pyi_out={python_output}",
            f"--grpc_python_out={python_output}", f"--go_out={go_output}",
            "--go_opt=paths=source_relative", f"--go-grpc_out={go_output}",
            "--go-grpc_opt=paths=source_relative",
            f"--plugin=protoc-gen-go={bin_dir / ('protoc-gen-go' + extension)}",
            f"--plugin=protoc-gen-go-grpc={bin_dir / ('protoc-gen-go-grpc' + extension)}",
            SCHEMA, env=env,
        )
        check_python_bindings(python_output)

        (go_output / "go.mod").write_text(
            "module github.com/BogdanPozhidaev/payout-rehearsal/contract-check\n"
            "\ngo 1.25.0\n\nrequire (\n"
            "\tgoogle.golang.org/grpc v1.76.0\n"
            "\tgoogle.golang.org/protobuf v1.36.10\n)\n",
            encoding="utf-8",
        )
        run("go", "mod", "tidy", cwd=go_output)
        run("go", "test", "./...", cwd=go_output)
    print("Contract verified: Python bindings and protobuf round trip, Go bindings compile.")


if __name__ == "__main__":
    main()
