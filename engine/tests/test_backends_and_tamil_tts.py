import sys
import tempfile
import unittest
from pathlib import Path

from ethiroli_engine.backends import BackendRegistry, LicenseTier, WorkerTtsBackend
from ethiroli_engine.backends.catalog import CHATTERBOX_LANGS, OMNIVOICE_LANGS, VOXCPM_LANGS
from ethiroli_engine.config import DataDir, RuntimeConfig
from ethiroli_engine.registry import EngineError
from ethiroli_engine.text_segmenter import segment_text


class TestBackendsAndTamilTts(unittest.TestCase):
    def test_indic_language_coverage(self) -> None:
        for lang in ("ta", "hi", "te", "ml", "kn", "mr", "bn", "pa"):
            self.assertIn(lang, OMNIVOICE_LANGS)
        self.assertIn("hi", VOXCPM_LANGS)
        self.assertNotIn("ta", VOXCPM_LANGS)
        self.assertIn("hi", CHATTERBOX_LANGS)
        self.assertNotIn("ta", CHATTERBOX_LANGS)

    def test_backend_selection_and_license_tiers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = DataDir(root / "data")
            data.ensure_dirs()

            # Simulate installed omnivoice + voxcpm models
            ov_dir = root / "models" / "omnivoice"
            ov_dir.mkdir(parents=True)
            (ov_dir / "config.json").write_text("{}", encoding="utf-8")
            (ov_dir / ".ethiroli-setup-ok").write_text("ok", encoding="utf-8")

            vc_dir = root / "models" / "voxcpm"
            vc_dir.mkdir(parents=True)
            for fn in ("model.safetensors", "audiovae.pth", "config.json", ".ethiroli-setup-ok"):
                (vc_dir / fn).write_text("ok", encoding="utf-8")

            runtime = RuntimeConfig(
                {
                    "device": {"backend": "cpu"},
                    "paths": {"runtime_root": str(root)},
                    "python": {"omnivoice": sys.executable, "voxcpm": sys.executable},
                }
            )
            reg = BackendRegistry()
            reg.configure(runtime, data)

            # Tamil & Telugu must select OmniVoice
            self.assertEqual(reg.select("ta").name, "omnivoice")
            self.assertEqual(reg.select("te").name, "omnivoice")
            # VoxCPM2 explicitly requested for Tamil must fail cleanly
            with self.assertRaises(EngineError) as ctx:
                reg.select("ta", preferred="voxcpm")
            self.assertEqual(ctx.exception.code, "bad_request")
            # Hindi works on VoxCPM2 (permissive Apache-2.0) when preferred
            hi_backend = reg.select("hi", preferred="voxcpm")
            self.assertEqual(hi_backend.license_tier, LicenseTier.PERMISSIVE)

    def test_multilingual_text_segmenter(self) -> None:
        tamil = "வணக்கம் நண்பர்களே. இது எதிரொலி குரல் தளம்! நீங்கள் எப்படி இருக்கிறீர்கள்?"
        chunks = segment_text(tamil, first_tokens=15, later_tokens=30)
        self.assertGreaterEqual(len(chunks), 1)
        self.assertTrue(all(c.strip() for c in chunks))

        hindi = "नमस्ते दोस्तों। यह एतिरोली है। आप कैसे हैं?"
        hi_chunks = segment_text(hindi, first_tokens=10, later_tokens=20)
        self.assertGreaterEqual(len(hi_chunks), 2)


if __name__ == "__main__":
    unittest.main()
