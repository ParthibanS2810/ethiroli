import asyncio
import importlib.util
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from ethiroli_engine.workerproc import WorkerCancelled, WorkerClient, child_env, isolated_flags

WORKER_KIT_PATH = Path(__file__).resolve().parents[1] / "src" / "ethiroli_engine" / "worker_kit.py"


def _write_mock_worker(path: Path) -> None:
    path.write_text(
        textwrap.dedent(
            f"""
            import importlib.util
            import time
            from pathlib import Path

            spec = importlib.util.spec_from_file_location("worker_kit", {str(WORKER_KIT_PATH)!r})
            wk = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(wk)

            w = wk.Worker(idle_exit_s=60.0)
            state = {{"crashed_once": False, "released": False}}

            @w.op("echo")
            def op_echo(params):
                # Must route to stderr and NOT corrupt NDJSON stdout
                print("noisy C library print on stdout")
                return {{"echo": params.get("msg")}}

            @w.op("slow")
            def op_slow(params):
                for i in range(20):
                    w.check_cancel()
                    w.progress(w._active_id, step=i)
                    time.sleep(0.05)
                return {{"done": True}}

            @w.op("crash_once")
            def op_crash_once(params):
                flag_file = Path(params["flag"])
                if not flag_file.exists():
                    flag_file.write_text("1")
                    raise SystemExit(1)
                return {{"recovered": True}}

            @w.op("oom_until_evicted")
            def op_oom(params):
                evicted_marker = Path(params["evicted"])
                if not evicted_marker.exists():
                    raise wk.WorkerOutOfMemory("Simulated VRAM full")
                return {{"ok": True}}

            @w.op("release")
            def op_release(params):
                Path(params["evicted"]).write_text("released")
                return {{"released": True}}

            if __name__ == "__main__":
                raise SystemExit(w.run())
            """
        ).strip(),
        encoding="utf-8",
    )


class TestWorkerIpc(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        WorkerClient._registry.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.worker_py = Path(self.tmp.name) / "mock_worker.py"
        _write_mock_worker(self.worker_py)

    async def asyncTearDown(self) -> None:
        for w in list(WorkerClient._registry):
            await w.stop()
        WorkerClient._registry.clear()
        self.tmp.cleanup()

    async def test_echo_and_stdout_isolation(self) -> None:
        client = WorkerClient("echo", [sys.executable, *isolated_flags(), str(self.worker_py)], env=child_env())
        res = await client.call("echo", {"msg": "வணக்கம்"})
        self.assertEqual(res["echo"], "வணக்கம்")

    async def test_cooperative_cancel(self) -> None:
        client = WorkerClient("slow", [sys.executable, *isolated_flags(), str(self.worker_py)], env=child_env())
        events: list[dict] = []
        task = asyncio.create_task(client.call("slow", {}, on_progress=events.append))
        await asyncio.sleep(0.15)
        await client.cancel()
        with self.assertRaises(WorkerCancelled):
            await task

    async def test_crash_triggers_single_restart(self) -> None:
        flag = Path(self.tmp.name) / "crashed.flag"
        client = WorkerClient("crash", [sys.executable, *isolated_flags(), str(self.worker_py)], env=child_env())
        res = await client.call("crash_once", {"flag": str(flag)})
        self.assertTrue(res["recovered"])

    async def test_oom_evicts_idle_worker(self) -> None:
        # Use a dedicated idle worker that marks evicted_marker on stop/release
        evicted_marker = Path(self.tmp.name) / "evicted.flag"
        idle_py = Path(self.tmp.name) / "idle_worker.py"
        idle_py.write_text(
            textwrap.dedent(
                f"""
                import importlib.util
                from pathlib import Path
                spec = importlib.util.spec_from_file_location("worker_kit", {str(WORKER_KIT_PATH)!r})
                wk = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(wk)
                w = wk.Worker(idle_exit_s=60.0)
                @w.op("ping")
                def op_ping(p): return {{"pong": True}}
                @w.op("release")
                def op_rel(p):
                    Path({str(evicted_marker)!r}).write_text("1")
                    return {{"released": True}}
                if __name__ == "__main__":
                    raise SystemExit(w.run())
                """
            ).strip(),
            encoding="utf-8",
        )
        idle_client = WorkerClient("idle", [sys.executable, *isolated_flags(), str(idle_py)], env=child_env())
        await idle_client.call("ping")

        main_client = WorkerClient("main", [sys.executable, *isolated_flags(), str(self.worker_py)], env=child_env())
        res = await main_client.call("oom_until_evicted", {"evicted": str(evicted_marker)})
        self.assertTrue(res["ok"])
        self.assertTrue(evicted_marker.exists())


if __name__ == "__main__":
    unittest.main()
