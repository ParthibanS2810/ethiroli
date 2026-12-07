import tempfile
import unittest
import zipfile
from pathlib import Path

from ethiroli_engine.book import import_text, split_chapters
from ethiroli_engine.redub import CEILING_LINEAR, detect_script_lang, format_ass, format_srt, mix_ducked, nllb_code


class TestRedubAndBook(unittest.TestCase):
    def test_indic_flores_codes_and_script_detection(self) -> None:
        self.assertEqual(nllb_code("ta"), "tam_Taml")
        self.assertEqual(nllb_code("hi"), "hin_Deva")
        self.assertEqual(nllb_code("te"), "tel_Telu")
        self.assertEqual(nllb_code("ml"), "mal_Mlym")
        self.assertEqual(nllb_code("kn"), "kan_Knda")
        self.assertEqual(detect_script_lang("வணக்கம் நண்பர்களே"), "ta")
        self.assertEqual(detect_script_lang("नमस्ते दोस्तों"), "hi")
        self.assertEqual(detect_script_lang("నమస్కారం"), "te")

    def test_dubmix_limits_peak_to_minus_1_dbfs(self) -> None:
        vocals = [0.5] * 2000 + [0.0] * 2000
        bg = [0.6] * 4000
        mixed = mix_ducked(vocals, bg, sample_rate=1000)
        self.assertEqual(len(mixed), 4000)
        self.assertLessEqual(max(abs(s) for s in mixed), CEILING_LINEAR + 1e-6)

    def test_subtitle_formats(self) -> None:
        segs = [{"start": 0.0, "end": 2.5, "text": "வணக்கம்! இது எதிரொலி."}]
        srt = format_srt(segs)
        self.assertIn("00:00:00,000 --> 00:00:02,500", srt)
        ass = format_ass(segs)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:02.50,Default", ass)

    def test_book_import_markdown_and_epub(self) -> None:
        chapters = split_chapters("# Chapter 1\nHello world.\n# Chapter 2\nவணக்கம்.")
        self.assertEqual(len(chapters), 2)
        self.assertEqual(chapters[0]["title"], "Chapter 1")
        self.assertEqual(chapters[1]["title"], "Chapter 2")

        with tempfile.TemporaryDirectory() as tmp:
            epub = Path(tmp) / "sample.epub"
            with zipfile.ZipFile(epub, "w") as zf:
                zf.writestr("OEBPS/ch1.xhtml", "<html><body><h1>Ch 1</h1><p>Vanakkam</p></body></html>")
            res = import_text(epub)
            self.assertEqual(res["chapter_count"], 1)
            self.assertIn("Vanakkam", res["chapters"][0]["text"])


if __name__ == "__main__":
    unittest.main()
