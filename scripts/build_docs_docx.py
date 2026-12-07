"""Generate professionally designed Ethiroli_Architecture_and_Runbook.docx."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

INDIGO_DARK = RGBColor(0x0F, 0x17, 0x2A)
INDIGO_ACCENT = RGBColor(0x1E, 0x1B, 0x4B)
SAFFRON = RGBColor(0xEA, 0x58, 0x0C)
CYAN_DARK = RGBColor(0x02, 0x84, 0xC7)
SLATE_TEXT = RGBColor(0x33, 0x41, 0x55)
MUTED_TEXT = RGBColor(0x64, 0x74, 0x8B)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def _set_cell_bg(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=100, bottom=100, left=140, right=140) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _add_callout(doc: Document, title: str, body: str, border_hex: str = "0284C7", bg_hex: str = "F0F9FF") -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    _set_cell_bg(cell, bg_hex)
    _set_cell_margins(cell, top=120, bottom=120, left=200, right=160)
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'  <w:left w:val="single" w:sz="24" w:space="0" w:color="{border_hex}"/>'
        f'  <w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
        f"</w:tcBorders>"
    )
    tc_pr.append(borders)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    r_title = p.add_run(title + "\n")
    r_title.bold = True
    r_title.font.size = Pt(10.5)
    r_title.font.color.rgb = INDIGO_DARK
    r_body = p.add_run(body)
    r_body.font.size = Pt(9.5)
    r_body.font.color.rgb = SLATE_TEXT
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def _add_styled_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"

    for j, h in enumerate(headers):
        cell = tbl.cell(0, j)
        _set_cell_bg(cell, "0F172A")
        _set_cell_margins(cell, top=110, bottom=110, left=130, right=130)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = WHITE

    for i, row in enumerate(rows):
        bg = "F8FAFC" if i % 2 == 0 else "FFFFFF"
        for j, val in enumerate(row):
            cell = tbl.cell(i + 1, j)
            _set_cell_bg(cell, bg)
            _set_cell_margins(cell, top=90, bottom=90, left=130, right=130)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(val)
            run.font.size = Pt(9)
            run.font.color.rgb = SLATE_TEXT
            if j == 0:
                run.bold = True
                run.font.color.rgb = INDIGO_DARK
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def _add_h1(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    p_pr = p._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="4" w:color="CBD5E1"/></w:pBdr>'
    )
    p_pr.append(p_bdr)
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(15)
    r.font.color.rgb = INDIGO_DARK


def _add_h2(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(12)
    r.font.color.rgb = CYAN_DARK


def _add_body(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.2
    r = p.add_run(text)
    r.font.size = Pt(10)
    r.font.color.rgb = SLATE_TEXT


def _add_bullet(doc: Document, lead: str, rest: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    r1 = p.add_run(lead)
    r1.bold = True
    r1.font.size = Pt(9.5)
    r1.font.color.rgb = INDIGO_DARK
    r2 = p.add_run(rest)
    r2.font.size = Pt(9.5)
    r2.font.color.rgb = SLATE_TEXT


def _add_code(doc: Document, lines: str) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    _set_cell_bg(cell, "0F172A")
    _set_cell_margins(cell, top=100, bottom=100, left=140, right=140)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(lines.strip())
    r.font.name = "Consolas"
    r.font.size = Pt(8.5)
    r.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def build_docx(out_path: Path) -> None:
    doc = Document()

    for sec in doc.sections:
        sec.top_margin = Inches(0.8)
        sec.bottom_margin = Inches(0.8)
        sec.left_margin = Inches(0.85)
        sec.right_margin = Inches(0.85)
        sec.different_first_page_header_footer = True

        hdr = sec.header.paragraphs[0]
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hr = hdr.add_run("Ethiroli (எதிரொலி)  •  Architecture & Operational Runbook")
        hr.font.size = Pt(8.5)
        hr.font.color.rgb = MUTED_TEXT

        ftr = sec.footer.paragraphs[0]
        ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fr = ftr.add_run("Apache-2.0 Clean-Room Sovereign Studio  |  100% Local Inference")
        fr.font.size = Pt(8.5)
        fr.font.color.rgb = MUTED_TEXT

    # --- Cover Page ---
    doc.add_paragraph().paragraph_format.space_after = Pt(36)
    p_tag = doc.add_paragraph()
    r_tag = p_tag.add_run("SOVEREIGN VOICE & DUBBING STUDIO")
    r_tag.bold = True
    r_tag.font.size = Pt(10)
    r_tag.font.color.rgb = SAFFRON

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_after = Pt(6)
    r_title = p_title.add_run("Ethiroli (எதிரொலி)")
    r_title.bold = True
    r_title.font.size = Pt(28)
    r_title.font.color.rgb = INDIGO_DARK

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(24)
    r_sub = p_sub.add_run("System Architecture, How It Works & Operational Runbook")
    r_sub.font.size = Pt(14)
    r_sub.font.color.rgb = CYAN_DARK

    _add_callout(
        doc,
        "Clean-Room & Sovereignty Guarantee",
        "Ethiroli is built 100% clean-room under Apache-2.0 with zero telemetry, offline-enforced "
        "model execution (HF_HUB_OFFLINE=1), and explicit license-tier badging across Tamil, Hindi, "
        "Telugu, Malayalam, Kannada, and 55+ global languages.",
    )

    _add_styled_table(
        doc,
        ["Property", "Specification"],
        [
            ["Project", "Ethiroli (எதிரொலி — echo / mirrored voice)"],
            ["License", "Apache License, Version 2.0 (original code & brand assets)"],
            ["Control Plane", "Rust Workspace (Axum 0.8, Tokio, ethiroli-protocol, supervisor, mcp, audio)"],
            ["ML Runtime", "Python 3.12 / 3.14 Isolated Multi-Venv Workers (uv)"],
            ["Studio UI", "Next.js 15 + React 19 + Tailwind CSS v4 + Lucide Icons (Static Export)"],
            ["Contract Source", "contract/protocol.json (48 RPC methods, 10 events, 8 error codes)"],
        ],
    )

    doc.add_page_break()

    # --- Section 1: Architecture ---
    _add_h1(doc, "1. System Architecture")
    _add_body(
        doc,
        "Ethiroli separates its user interface, security/process control plane, native audio DSP, "
        "and GPU/ML inference into four decoupled layers communicating over bounded local protocols.",
    )
    _add_styled_table(
        doc,
        ["Layer", "Components", "Responsibility"],
        [
            [
                "Studio UI (ui/)",
                "Next.js 15, Tailwind v4, TiltCard, EthiroliLogo",
                "Glassmorphic/claymorphic Bento UI for Speak, Voices, Train, Redub, Book, Settings.",
            ],
            [
                "Rust Control Plane (crates/)",
                "protocol, supervisor, api, server, mcp",
                "Process locking, rotating logs, bounded NDJSON, Axum REST/SSE, /v1/audio/speech, MCP.",
            ],
            [
                "Audio DSP (ethiroli-audio)",
                "hound WAV I/O, WsolaStretcher, dBFS meter",
                "16-bit/float WAV read/write, linear resampling, 0.25-4.0x pitch-preserving time stretch.",
            ],
            [
                "ML Engine (engine/)",
                "server.py, memguard, worker_kit, workerproc",
                "Subprocess-isolated TTS/VC/ASR/Translation workers with 3-tier OOM recovery.",
            ],
        ],
    )

    # --- Section 2: How It Works ---
    _add_h1(doc, "2. How Every Pipeline Works")

    _add_h2(doc, "2.1 Voice Cloning & Indic Speech Synthesis")
    _add_bullet(doc, "Language Routing: ", "BackendRegistry selects OmniVoice for Tamil (ta), Telugu (te), Malayalam (ml), Kannada (kn), and 57 other languages, while supporting VoxCPM2 (Apache-2.0) and Chatterbox (MIT) for Hindi and global languages.")
    _add_bullet(doc, "Progressive Streaming: ", "text_segmenter.py splits Latin, Indic danda, and CJK text into small initial chunks (40 tokens) growing to 70 tokens for rapid first-audio playback.")
    _add_bullet(doc, "Unified Speech Queue: ", "EngineHub.speech_lock serializes both /rpc tts.generate and OpenAI /v1/audio/speech to prevent 409 busy collisions.")

    _add_h2(doc, "2.2 Subprocess Isolation & 3-Tier OOM Recovery")
    _add_bullet(doc, "FD Isolation: ", "Both EngineServer and Worker duplicate FD 1 for private NDJSON and route sys.stdout to sys.stderr so C/CUDA prints never corrupt framing.")
    _add_bullet(doc, "VRAM Fences: ", "worker_kit.gpu_fence() reserves 1.5 GB (0.5 GB on <=6 GB GPUs) for the desktop compositor.")
    _add_bullet(doc, "3-Tier Recovery: ", "On CUDA OOM: (1) Worker lowers reserve to 0.15 GB and retries -> (2) WorkerClient sends 'release' to idle workers -> (3) WorkerClient terminates idle workers -> (4) Backend falls back to CPU.")

    _add_h2(doc, "2.3 Dataset Quality & RVC Voice Training")
    _add_bullet(doc, "Quality Scoring (dataset.py): ", "Measures SNR, clipping %, silence %, and duration, assigning verdicts (ok, warn, bad) and readiness tiers (too_short, zero_shot, trainable, great).")
    _add_bullet(doc, "Safe Checkpoint Guard (rvcfile.py): ", "Inspects .pth pickle opcodes via pickletools.genops against an allowlist before loading, blocking arbitrary code execution.")
    _add_bullet(doc, "VRAM-Safe Training (training.py): ", "Releases all TTS workers before starting, selects batch sizes (8/6/4/2) from VRAM, and confirms epoch e only after epoch e+1 begins.")

    _add_h2(doc, "2.4 Video/Audio Redub & Audiobook Pipelines")
    _add_bullet(doc, "Redub (redub/): ", "Maps ISO codes to NLLB-200 Flores-200 (tam_Taml, hin_Deva, tel_Telu), mixes vocals with adaptive attack/release background ducking and -1 dBFS peak limiting (dubmix.py), and formats SRT/ASS subtitles.")
    _add_bullet(doc, "Book (book.py): ", "Imports TXT, MD, HTML, SRT, VTT, and zip-bomb-capped EPUBs (300 MB / 512 MB limits), splits English/Tamil/Hindi chapters, and persists atomic state.json.")

    # --- Section 3: Security & Licensing ---
    _add_h1(doc, "3. Security & License Tiers")
    _add_bullet(doc, "Bearer Auth & Loopback Isolation: ", "check_bind() refuses non-loopback binds without a 32-byte 0o600 token (ConstantTimeEq). Loopback mode validates Host, Origin, and Sec-Fetch-Site against DNS rebinding.")
    _add_bullet(doc, "Path Traversal & UNC SSRF Guard: ", "files.rs performs lexical normalization before canonicalize(), blocking relative paths, .. escapes, symlink escapes, and Windows \\\\?\\ / \\\\.\\ / UNC paths.")
    _add_styled_table(
        doc,
        ["License Tier", "Models / Components", "Policy"],
        [
            ["permissive", "VoxCPM2 (Apache-2.0), Chatterbox (MIT), Whisper (MIT), RVC (MIT)", "Commercial-OK"],
            ["non_commercial", "OmniVoice (CC BY-NC 4.0), NLLB-200 (CC BY-NC 4.0), Demucs (NC)", "Research / Personal"],
            ["copyleft", "Seed-VC (GPL-3.0)", "Local opt-in fetch only"],
        ],
    )

    # --- Section 4: Operational Runbook ---
    _add_h1(doc, "4. Operational Runbook")
    _add_h2(doc, "4.1 Neural GPU Setup & Starting the Studio")
    _add_code(
        doc,
        "# Optional: Install CUDA PyTorch + OmniVoice weights + 6 human sample voices\n"
        ".venv/bin/python tools/setup/install_omnivoice.py\n"
        "runtime/omnivoice/.venv/bin/python tools/setup/seed_human_voices.py\n\n"
        "# Start API + Python engine (127.0.0.1:8765) and Studio UI (localhost:3000)\n"
        "./scripts/dev.sh\n\n"
        "# Generate a 0o600 bearer token and bind to LAN\n"
        "cargo run -p ethiroli-server -- --data-dir ./data token new\n"
        "cargo run -p ethiroli-server -- --bind 0.0.0.0:8765 --require-token --data-dir ./data",
    )

    _add_h2(doc, "4.2 Verification & CI Commands")
    _add_code(
        doc,
        "# 1. Rust workspace (12 tests incl. Rust-to-Python E2E)\n"
        "cargo test --workspace\n\n"
        "# 2. Python ML engine (21 tests)\n"
        "PYTHONPATH=engine/src .venv/bin/python -m unittest discover -s engine/tests -v\n\n"
        "# 3. Studio UI typecheck & static export\n"
        "cd ui && npm run lint && npm run build",
    )

    _add_h2(doc, "4.3 Incident & Troubleshooting Playbook")
    _add_styled_table(
        doc,
        ["Symptom", "Root Cause", "Resolution"],
        [
            ["AlreadyLocked on startup", "Another server owns data/engine.lock", "Stop existing process before relaunching."],
            ["401 Unauthorized / 403 Forbidden", "Missing bearer token or cross-site Origin", "Pass Authorization: Bearer <token> or use loopback Host."],
            ["no_memory from TTS worker", "GPU VRAM exhausted", "Engine auto-evicts idle workers and falls back to CPU; check models.status."],
            ["Engine crash investigation", "Subprocess stderr trace", "Inspect latest data/logs/engine.<ts>.<pid>.log (last 5 retained)."],
        ],
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


if __name__ == "__main__":
    dest = Path(__file__).resolve().parents[1] / "docs" / "Ethiroli_Architecture_and_Runbook.docx"
    build_docx(dest)
    print(f"Generated {dest} ({dest.stat().st_size} bytes)")
