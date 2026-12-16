"""Manage the local Go process and its authenticated gRPC connection."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as StartupTimeout
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time
from typing import Optional, Tuple, cast

import grpc
from google.protobuf.json_format import MessageToDict, Parse, ParseError
from grpc_health.v1 import health_pb2, health_pb2_grpc
from rehearsal.v1 import rehearsal_pb2 as pb, rehearsal_pb2_grpc as rpc


from ..application import Evidence, Report, ResultView, RunStatus


SERVICE = "rehearsal.v1.RehearsalService"
REVISION = 1


class EngineError(RuntimeError):
    """The local engine could not return a valid result."""


class LocalEngine:
    def __init__(self, binary: Path, startup_timeout: float = 5, run_timeout: float = 30):
        self.binary = binary.resolve()
        self.startup_timeout = startup_timeout
        self.run_timeout = run_timeout
        self.process: Optional[subprocess.Popen] = None
        self.channel: Optional[grpc.Channel] = None
        self.metadata: Tuple[Tuple[str, str], ...] = ()

    def __enter__(self) -> "LocalEngine":
        deadline = time.monotonic() + self.startup_timeout
        secret = secrets.token_hex(32)
        self.metadata = (("rehearsal-session", secret),)
        try:
            self.process = subprocess.Popen(
                [str(self.binary), "serve"],
                env=dict(os.environ, REHEARSAL_SESSION=secret),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            )
            with ThreadPoolExecutor(max_workers=1) as startup:
                assert self.process.stdout is not None
                pending = startup.submit(self.process.stdout.readline, 512)
                try:
                    line = pending.result(timeout=max(0.0, deadline - time.monotonic()))
                except StartupTimeout:
                    self.close()
                    raise EngineError("engine startup timed out") from None
            address = json.loads(line)["address"]
            if not isinstance(address, str) or re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", address) is None:
                raise EngineError("invalid engine address")
            if int(address.rsplit(":", 1)[1]) > 65535:
                raise EngineError("invalid engine port")
            self.channel = grpc.insecure_channel(
                address,
                options=(
                    ("grpc.max_send_message_length", 16 << 20),
                    ("grpc.max_receive_message_length", 32 << 20),
                    ("grpc.enable_retries", 0),
                ),
            )
            health = health_pb2_grpc.HealthStub(self.channel).Check(
                health_pb2.HealthCheckRequest(service=SERVICE),
                metadata=self.metadata, timeout=max(0.0, deadline - time.monotonic()),
                wait_for_ready=True,
            )
            if health.status != health_pb2.HealthCheckResponse.SERVING:
                raise EngineError("engine health check did not report readiness")
        except (OSError, ValueError, KeyError, TypeError, grpc.RpcError) as error:
            self.close()
            raise EngineError("could not start the local engine") from error
        except BaseException:
            self.close()
            raise
        return self

    def close(self) -> None:
        if self.channel is not None:
            self.channel.close()
            self.channel = None
        if self.process is not None:
            try:
                if self.process.stdin is not None:
                    self.process.stdin.close()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            finally:
                if self.process.stdout is not None:
                    self.process.stdout.close()
                self.process = None

    def __exit__(self, *exc: object) -> None:
        self.close()

    def call(self, request: pb.RunRequest) -> pb.RunResponse:
        if self.channel is None:
            raise EngineError("local engine has not been started")
        response = rpc.RehearsalServiceStub(self.channel).Run(
            request, metadata=self.metadata, timeout=self.run_timeout,
        )
        if (response.request_id != request.request_id
            or response.contract_revision != request.contract_revision
            or not response.engine_version or not response.HasField("result")):
            raise EngineError("invalid or uncorrelated engine response")
        return response

    def run(self, payload: str, request_id: str) -> Report:
        try:
            request = Parse(payload, pb.RunRequest())
        except (ParseError, TypeError, RecursionError, ValueError):
            raise EngineError("input is not a valid rehearsal request") from None
        request.request_id = request_id
        canonical = MessageToDict(request)
        canonical.pop("requestId", None)
        fingerprint = hashlib.sha256(
            json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        try:
            response = self.call(request)
        except grpc.RpcError as error:
            raise EngineError(f"{error.code().name}: {error.details()}") from None
        evidence = [
            Evidence(event.event_id, event.source.source_id, event.source.record_id,
                     event.WhichOneof("body") or "", event.occurred_at.ToJsonString(),
                     event.observed_at.ToJsonString(), event.stream_id)
            for event in request.events
            if (event.observed_at.seconds, event.observed_at.nanos) <= (
                request.spec.report_at.seconds, request.spec.report_at.nanos)
        ]
        references = {event.event_id for event in evidence}
        entries = [*response.result.findings, *response.result.baseline.postings,
                   *response.result.baseline.decisions, *response.result.candidate.postings,
                   *response.result.candidate.decisions]
        if any(identifier not in references for item in entries for identifier in item.evidence_ids):
            raise EngineError("engine response refers to unavailable evidence")
        if not response.result.HasField("baseline") or not response.result.HasField("candidate"):
            raise EngineError("engine response lacks replay snapshots")
        try:
            status = RunStatus(pb.RunStatus.Name(response.result.status))
        except ValueError:
            raise EngineError("engine returned an unsupported run status") from None
        return Report(status, request.manifest.dataset_id, request.spec.switch_at.ToJsonString(),
                      request.spec.report_at.ToJsonString(), response.engine_version, fingerprint,
                      cast(ResultView, MessageToDict(response.result)), evidence)
