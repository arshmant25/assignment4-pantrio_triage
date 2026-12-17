"""Draft the course report from docs/report_notes.md into the template `Final project report.docx`.

Sections 1-11 are filled; the template's instruction paragraphs are removed. "Declaration of use of AI"
gets a visible stub and "Reflection" is left EMPTY on purpose (the student writes it without AI).
Output: deliverables/Final_project_report_DRAFT.docx

Usage: python scripts/fill_report_docx.py [path/to/template.docx]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "Final project report.docx"
NOTES = ROOT / "docs" / "report_notes.md"
OUT = ROOT / "deliverables" / "Final_project_report_DRAFT.docx"


def parse_notes() -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    cur = None
    for line in NOTES.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\d+)\.", line)
        if m:
            cur = m.group(1)
            sections[cur] = []
        elif line.startswith("## "):
            cur = None
        elif cur:
            sections[cur].append(line)
    return sections


def add_runs(p, text: str) -> None:
    # **bold** and `code`
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`|(?<![*\w])\*[^*\s][^*]*\*(?![*\w]))", text):
        if not part:
            continue
        if part.startswith("**"):
            r = p.add_run(part[2:-2]); r.bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            r = p.add_run(part[1:-1]); r.italic = True
        elif part.startswith("`"):
            r = p.add_run(part[1:-1]); r.font.name = "Consolas"; r.font.size = Pt(9)
        else:
            p.add_run(part)


def blocks(lines: list[str]) -> list[tuple[str, str]]:
    """Merge markdown lines into (kind, text): kind = para | bullet | sub."""
    out: list[tuple[str, str]] = []
    for raw in lines:
        if not raw.strip():
            out.append(("break", ""))
            continue
        m = re.match(r"^(\s*)[-*] (.*)$", raw)
        if m:
            out.append(("sub" if len(m.group(1)) >= 2 else "bullet", m.group(2).strip()))
        elif raw.startswith("  ") and out and out[-1][0] in ("bullet", "sub"):
            out[-1] = (out[-1][0], out[-1][1] + " " + raw.strip())
        elif out and out[-1][0] == "para":
            out[-1] = ("para", out[-1][1] + " " + raw.strip())
        else:
            out.append(("para", raw.strip()))
    return [b for b in out if b[0] != "break"]


def insert_after(anchor, kind: str, text: str, style):
    new_p = anchor._parent.add_paragraph(style=style)  # created at end, then moved
    anchor._p.addnext(new_p._p)
    if kind == "bullet":
        new_p.paragraph_format.left_indent = Pt(14)
        new_p.paragraph_format.first_line_indent = Pt(-10)
        new_p.add_run("• ")
    elif kind == "sub":
        new_p.paragraph_format.left_indent = Pt(28)
        new_p.paragraph_format.first_line_indent = Pt(-10)
        new_p.add_run("– ")
    add_runs(new_p, text)
    return new_p


def main() -> None:
    doc = Document(str(TEMPLATE))
    notes = parse_notes()
    body_style = doc.styles["normal1"]
    paras = list(doc.paragraphs)
    headings = [(i, p) for i, p in enumerate(paras) if p.style.name.startswith("Heading 3")]
    for idx, (i, h) in enumerate(headings):
        nxt = headings[idx + 1][0] if idx + 1 < len(headings) else len(paras)
        # remove template instruction paragraphs under this heading
        for p in paras[i + 1:nxt]:
            p._p.getparent().remove(p._p)       # instructions and empty spacer lines
        m = re.match(r"^\s*(\d+)\s*\.", h.text)
        anchor = h
        if m and m.group(1) in notes:
            for kind, text in blocks(notes[m.group(1)]):
                anchor = insert_after(anchor, kind, text, body_style)
        elif h.text.strip().startswith("Declaration"):
            p = insert_after(anchor, "para", "[TO BE COMPLETED BY THE STUDENT: which AI tools were used for coding and "
                                             "for writing this report, and how they were used.]", body_style)
            for r in p.runs:
                r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
        elif h.text.strip().startswith("Reflection"):
            p = insert_after(anchor, "para", "[TO BE WRITTEN BY THE STUDENT WITHOUT AI.]", body_style)
            for r in p.runs:
                r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT))
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
