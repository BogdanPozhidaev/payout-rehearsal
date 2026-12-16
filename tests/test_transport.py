from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from threading import Event
import unittest

import grpc
from grpc_health.v1 import health_pb2, health_pb2_grpc
from rehearsal.v1 import rehearsal_pb2 as pb, rehearsal_pb2_grpc as rpc

from payout_rehearsal.adapters.engine import LocalEngine, SERVICE


ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / ".build" / "bin" / ("rehearsal-engine.exe" if os.name == "nt" else "rehearsal-engine")


class TransportTest(unittest.TestCase):
    def test_auth_validation_and_shutdown(self):
        with LocalEngine(BINARY) as engine:
            process = engine.process
            self.assertIsNone(process.poll())
            health = health_pb2_grpc.HealthStub(engine.channel)
            with self.assertRaises(grpc.RpcError) as denied:
                health.Check(health_pb2.HealthCheckRequest(service=SERVICE), timeout=1)
            self.assertEqual(denied.exception.code(), grpc.StatusCode.UNAUTHENTICATED)
            for request, expected in (
                (pb.RunRequest(request_id="test", contract_revision=9), grpc.StatusCode.FAILED_PRECONDITION),
                (pb.RunRequest(request_id="test", contract_revision=1), grpc.StatusCode.INVALID_ARGUMENT),
            ):
                with self.assertRaises(grpc.RpcError) as rejected:
                    engine.call(request)
                self.assertEqual(rejected.exception.code(), expected)
        self.assertEqual(process.poll(), 0)

    def test_deadline_exhaustion_preserves_server_availability(self):
        class SlowService(rpc.RehearsalServiceServicer):
            def Run(self, request, context):
                if request.request_id == "too-slow":
                    finished = Event()
                    if context.add_callback(finished.set):
                        finished.wait(timeout=2)
                return pb.RunResponse(request_id=request.request_id, contract_revision=1,
                                      engine_version="test", result=pb.RunResult())

        with ThreadPoolExecutor(max_workers=1) as pool:
            server = grpc.server(pool)
            rpc.add_RehearsalServiceServicer_to_server(SlowService(), server)
            port = server.add_insecure_port("127.0.0.1:0")
            server.start()
            engine = LocalEngine(BINARY, run_timeout=0.1)
            engine.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
            try:
                grpc.channel_ready_future(engine.channel).result(timeout=3)
                with self.assertRaises(grpc.RpcError) as expired:
                    engine.call(pb.RunRequest(request_id="too-slow", contract_revision=1))
                self.assertEqual(expired.exception.code(), grpc.StatusCode.DEADLINE_EXCEEDED)
                engine.run_timeout = 2
                response = engine.call(pb.RunRequest(request_id="normal", contract_revision=1))
                self.assertEqual(response.request_id, "normal")
            finally:
                engine.close()
                server.stop(grace=0).wait(timeout=3)
