import math
import pickle
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from ethiroli_engine.dataset import add_part, assess_recording, dataset_summary, remove_part
from ethiroli_engine.rvcfile import inspect_pickle_stream, validate_rvc_checkpoint
from ethiroli_engine.training import confirm_checkpoint_epoch, pick_batch_size


def _write_sine_wav(path: Path, sr: int = 24_000, dur_s: float = 4.0, amp: float = 0.4) -> None:
    n = int(sr * dur_s)
    frames = bytearray()
    for i in range(n):
        sample = int(amp * 32767.0 * math.sin(2.0 * math.pi * 220.0 * i / sr))
        frames.extend(struct.pack("<h", sample))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


class TestDatasetAndTraining(unittest.TestCase):
    def test_recording_quality_and_dataset_ingest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "sample.wav"
            _write_sine_wav(wav, sr=24_000, dur_s=5.0, amp=0.4)
            metrics = assess_recording(wav)
            self.assertEqual(metrics.sample_rate, 24_000)
            self.assertGreater(metrics.duration_s, 4.9)
            self.assertIn(metrics.verdict, ("ok", "warn"))

            vdir = root / "voice_kural"
            vdir.mkdir()
            res = add_part(vdir, wav)
            self.assertEqual(res["summary"]["count"], 1)
            self.assertTrue((vdir / "reference.wav").is_file())

            removed = remove_part(vdir, res["part"]["file"])
            self.assertEqual(removed["count"], 0)
            self.assertEqual(dataset_summary(vdir)["tier"], "too_short")

    def test_rvc_pickle_validator_blocks_unsafe_globals(self) -> None:
        safe_pkl = pickle.dumps({"weight": [1, 2, 3]}, protocol=4)
        self.assertIsNone(inspect_pickle_stream(safe_pkl))

        # Construct a pickle referencing os.system
        evil_pkl = b"cos\nsystem\n(S'echo pwn'\ntR."
        problem = inspect_pickle_stream(evil_pkl)
        self.assertIsNotNone(problem)
        assert problem is not None
        self.assertIn("Disallowed", problem)

        with tempfile.TemporaryDirectory() as tmp:
            bad_pth = Path(tmp) / "bad.pth"
            bad_pth.write_bytes(evil_pkl * 20)
            self.assertIsNotNone(validate_rvc_checkpoint(bad_pth))

    def test_batch_size_and_checkpoint_confirmation(self) -> None:
        self.assertEqual(pick_batch_size(16.0), (8, True))
        self.assertEqual(pick_batch_size(8.0), (6, True))
        self.assertEqual(pick_batch_size(6.0), (4, False))
        self.assertEqual(pick_batch_size(4.0), (2, False))
        self.assertEqual(confirm_checkpoint_epoch(0, 1), 0)
        self.assertEqual(confirm_checkpoint_epoch(4, 5), 4)
        self.assertEqual(confirm_checkpoint_epoch(5, 6), 5)


if __name__ == "__main__":
    unittest.main()
