
import argparse
import contextlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = pathlib.Path(__file__).resolve().parents[2] / "skills/type-registry/scripts"
sys.path.insert(0, str(SCRIPTS))
import type_registry as client
from java_audit import scan_constants


class SkillTests(unittest.TestCase):
    def test_pending_recovery_reuses_id(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "PENDING_PATH", pathlib.Path(tmp) / "pending"), patch.object(client, "load_config", return_value=("http://registry", 10, "x")):
            payload = {"namespace": "RankType", "count": 1}
            with patch.object(client, "request_json", side_effect=RuntimeError("timeout")):
                with self.assertRaisesRegex(RuntimeError, "UNKNOWN"):
                    client.allocate_safely(payload, "fixed-id")
            self.assertTrue(client.PENDING_PATH.exists())
            with patch.object(client, "request_json", return_value={"allocationId": "alloc_1", "values": [7], "items": [{"status": "ACTIVE", "value": 7, "allocationId": "alloc_1"}]}) as request, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(client.command_recover(None), 0)
                self.assertEqual(request.call_args.args[2]["requestId"], "fixed-id")
            self.assertFalse(client.PENDING_PATH.exists())

    def test_recover_rejects_wrong_series(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "PENDING_PATH", pathlib.Path(tmp) / "pending"):
            with patch.object(client, "load_config", return_value=("http://registry", 10, "x")):
                client.write_pending({"requestId": "fixed", "count": 1})
            with patch.object(client, "load_config", return_value=("http://registry", 10, "fengshen")):
                with self.assertRaisesRegex(RuntimeError, "different server or series"):
                    client.command_recover(None)

    def test_old_server_blocks_safe_allocate(self):
        with self.assertRaisesRegex(RuntimeError, "upgrade server"):
            client.require_idempotency({})

    def test_validation_exit_code(self):
        with patch.object(client, "validate_value", return_value={"valid": False}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(client.command_validate(argparse.Namespace(namespace="R", value=1, symbol="", project="")), 2)

    def test_ensure_conflict_does_not_write(self):
        args = argparse.Namespace(namespace="R", symbol="A", description="desc", project="P", requester="", requirement="", request_id="")
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "PENDING_PATH", pathlib.Path(tmp) / "pending"), patch.object(client, "resolve_active", return_value="R"), patch.object(client, "search_all", return_value=[{"id": 1, "symbol": "B", "status": "ACTIVE"}]), patch.object(client, "load_config", return_value=("http://registry", 10, "x")), patch.object(client, "allocate_safely") as allocate, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(client.command_ensure(args), 2)
            allocate.assert_not_called()

    def test_audit_literal_and_expression(self):
        entries, skipped = scan_constants("static final int A = 12; // static final int C = 1;\nstatic final long B = A + 1;")
        self.assertEqual(entries, [("A", 12)])
        self.assertEqual(skipped[0]["symbol"], "B")

    def test_unverified_error_keeps_pending(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "PENDING_PATH", pathlib.Path(tmp) / "pending"), patch.object(client, "load_config", return_value=("http://registry", 10, "x")):
            with patch.object(client, "request_json", side_effect=client.RegistryHTTPError(409, "series inactive")):
                with self.assertRaisesRegex(RuntimeError, "UNKNOWN"):
                    client.allocate_safely({"namespace": "R", "count": 1}, "fixed")
            self.assertTrue(client.PENDING_PATH.exists())

    def test_ensure_reuses_only_verified_entry(self):
        args = argparse.Namespace(namespace="R", symbol="A", description="desc", project="P", requester="", requirement="", request_id="")
        item = {"id": 1, "symbol": "A", "description": "desc", "status": "ACTIVE", "project": "P", "value": 7}
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "PENDING_PATH", pathlib.Path(tmp) / "pending"), patch.object(client, "resolve_active", return_value="R"), patch.object(client, "search_all", return_value=[item]), patch.object(client, "validate_value", return_value={"valid": True, "entry": item}), patch.object(client, "load_config", return_value=("http://registry", 10, "x")), patch.object(client, "allocate_safely") as allocate, contextlib.redirect_stdout(output):
            self.assertEqual(client.command_ensure(args), 0)
            allocate.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["action"], "REUSED")

    def test_batch_validation_nonzero(self):
        args = argparse.Namespace(namespace="R", values="1,2", project="")
        with patch.object(client, "resolve_active", return_value="R"), patch.object(client, "validate_value", side_effect=[{"valid": True}, {"valid": False}]), patch.object(client, "load_config", return_value=("http://registry", 10, "x")), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(client.command_validate_batch(args), 2)

    def test_project_context(self):
        args = argparse.Namespace(project=None, requester="explicit")
        with patch.object(client, "config_values", return_value={"project": "XH2", "requester": "default"}):
            client.context_defaults(args)
        self.assertEqual(args.project, "XH2")
        self.assertEqual(args.requester, "explicit")


if __name__ == "__main__":
    unittest.main()
