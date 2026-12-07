import tempfile
import unittest
from pathlib import Path

from ethiroli_engine import memguard
from ethiroli_engine.config import DataDir, RuntimeConfig, validate_id


class TestConfigAndMemguard(unittest.TestCase):
    def test_validate_id_rejects_traversal(self) -> None:
        for bad in ("", "..", "../etc", "a/b", "a\\b", ".hidden", "a..b"):
            with self.assertRaises(ValueError):
                validate_id(bad)
        self.assertEqual(validate_id("kural-ta_01"), "kural-ta_01")

    def test_cannot_disable_last_speech_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = DataDir(Path(tmp))
            data.set_component_enabled("voxcpm", False)
            data.set_component_enabled("chatterbox", False)
            with self.assertRaises(ValueError):
                data.set_component_enabled("omnivoice", False)

    def test_runtime_config_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            toml_path = Path(tmp) / "runtime.toml"
            toml_path.write_text('[device]\nbackend = "cuda"\nvram_gb = 8.0\n', encoding="utf-8")
            cfg = RuntimeConfig.load(toml_path)
            self.assertEqual(cfg.backend, "cuda")
            self.assertEqual(cfg.vram_gb, 8.0)

    def test_physical_memory_returns_tuple(self) -> None:
        mem = memguard.physical_memory()
        if mem is not None:
            total, avail = mem
            self.assertGreater(total, 0)
            self.assertGreater(avail, 0)


if __name__ == "__main__":
    unittest.main()
