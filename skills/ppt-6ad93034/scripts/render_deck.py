#!/usr/bin/env python3
"""Render PPTX to a fresh PDF and per-slide PNGs with LibreOffice + Poppler."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command: list[str]) -> subprocess.CompletedProcess:
    proc = subprocess.run(command, text=True, capture_output=True, timeout=240)
    if proc.returncode:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(command)}\n{proc.stdout}\n{proc.stderr}")
    return proc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()
    try:
        deck = args.deck.resolve()
        if not deck.is_file():
            raise RuntimeError(f"deck not found: {deck}")
        if not 72 <= args.dpi <= 600:
            raise RuntimeError("dpi must be between 72 and 600")
        office = shutil.which("libreoffice") or shutil.which("soffice")
        pdftoppm = shutil.which("pdftoppm")
        pdfinfo = shutil.which("pdfinfo")
        if not office or not pdftoppm or not pdfinfo:
            raise RuntimeError("LibreOffice/soffice, pdftoppm and pdfinfo are required")
        from pptx import Presentation
        expected_pages = len(Presentation(deck).slides)
        args.out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="deck-render-") as tmp:
            tmpdir = Path(tmp)
            profile = tmpdir / "lo-profile"
            convert = run([
                office, "--headless", f"-env:UserInstallation={profile.as_uri()}",
                "--convert-to", "pdf", "--outdir", str(tmpdir), str(deck),
            ])
            produced = tmpdir / (deck.stem + ".pdf")
            if not produced.is_file() or produced.stat().st_size == 0:
                raise RuntimeError(f"LibreOffice did not create a fresh PDF: {convert.stdout} {convert.stderr}")
            pdf_path = args.out / "presentation.pdf"
            shutil.copyfile(produced, pdf_path)
            info = run([pdfinfo, str(pdf_path)]).stdout
            pages_line = next((line for line in info.splitlines() if line.startswith("Pages:")), "")
            pages = int(pages_line.split(":", 1)[1].strip())
            if pages != expected_pages:
                raise RuntimeError(f"PDF page count {pages} != PPTX slide count {expected_pages}")
            run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf_path), str(args.out / "slide")])
        pngs = sorted(args.out.glob("slide-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        if len(pngs) != expected_pages or any(p.stat().st_size == 0 for p in pngs):
            raise RuntimeError(f"expected {expected_pages} nonempty slide PNGs, found {len(pngs)}")
        fonts = ""
        pdffonts = shutil.which("pdffonts")
        if pdffonts:
            fonts = run([pdffonts, str(pdf_path)]).stdout
        outputs = [pdf_path, *pngs]
        report = {
            "schema_version": "academic-deck-render-report/v1",
            "status": "rendered",
            "source_deck": deck.name,
            "source_deck_sha256": sha256(deck),
            "slide_count": expected_pages,
            "pdf_pages": pages,
            "png_count": len(pngs),
            "dpi": args.dpi,
            "pdf_fonts": fonts.splitlines(),
            "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in outputs},
            "technical_scope": "Fresh export, page counts and font inventory only; each PNG still requires visual review for overflow, clipping, glyph and layout defects.",
        }
        report_path = args.out / "render_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
