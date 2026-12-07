import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")


class TestEngineServerE2E(unittest.TestCase):
    def test_ndjson_server_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["PYTHONPATH"] = SRC_DIR
            proc = subprocess.Popen(
                [sys.executable, "-m", "ethiroli_engine", "serve", "--data-dir", tmp],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            assert proc.stdin is not None and proc.stdout is not None

            def read_msg() -> dict:
                line = proc.stdout.readline()
                self.assertTrue(line, "Unexpected EOF from engine stdout")
                return json.loads(line.decode("utf-8"))

            def send_req(req_id: str, method: str, params: dict | None = None) -> dict:
                payload = {"id": req_id, "method": method, "params": params or {}}
                proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
                proc.stdin.flush()
                while True:
                    msg = read_msg()
                    if msg.get("id") == req_id:
                        return msg

            try:
                ready = read_msg()
                self.assertEqual(ready["event"], "ready")
                self.assertEqual(ready["data"]["name"], "ethiroli-engine")

                hello = send_req("1", "hello")
                self.assertEqual(hello["result"]["name"], "ethiroli-engine")

                created = send_req("2", "voices.create", {"name": "Kural", "lang": "ta"})
                self.assertEqual(created["result"]["id"], "kural")

                listed = send_req("3", "voices.list")
                ids = {v["id"] for v in listed["result"]["voices"]}
                self.assertIn("kural", ids)
                self.assertIn("kural-ta", ids)
                self.assertGreaterEqual(len(ids), 7)

                renamed = send_req("4", "voices.rename", {"id": "kural", "name": "Kural Tamil"})
                self.assertEqual(renamed["result"]["name"], "Kural Tamil")

                deleted = send_req("5", "voices.delete", {"id": "kural"})
                self.assertEqual(deleted["result"]["deleted"], "kural")

                comps = send_req("6", "components.list")
                names = {c["name"] for c in comps["result"]["components"]}
                self.assertEqual(names, {"omnivoice", "voxcpm", "chatterbox", "preview"})

                shut = send_req("0", "shutdown")
                self.assertTrue(shut["result"]["ok"])
                proc.wait(timeout=5)
                self.assertEqual(proc.returncode, 0)
            finally:
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()


if __name__ == "__main__":
    unittest.main()
