"""Build the course report (draft) as a styled Word document.

The section headings follow the course template `Final project report.docx` (sections 1-11, "Declaration
of use of AI", "Reflection on the project"). Content comes from docs/report_notes.md and the final test
evaluation. "Declaration of use of AI" is a visible stub and "Reflection" is left EMPTY on purpose: the
student writes it without AI.

Output: deliverables/Final_project_report_DRAFT.docx
Usage:  python scripts/make_workflow_figure.py && python scripts/fill_report_docx.py
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "Final_project_report_DRAFT.docx"
EVAL = ROOT / "reports" / "eval_test_20261217_171726"
FIG_WORKFLOW = ROOT / "deliverables" / "figures" / "workflow.png"

FONT, MONO = "Calibri", "Consolas"
NAVY = RGBColor(0x1F, 0x38, 0x64)
GREY = RGBColor(0x59, 0x59, 0x59)
RED = RGBColor(0xC0, 0x00, 0x00)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
HEADER_FILL, BAND_FILL, CODE_FILL, NOTE_FILL = "1F3864", "EEF2F7", "F2F2F2", "FDECEA"
BORDER = "A6B4C8"
CONTENT_W = 16.0  # cm (A4 21 cm minus 2 x 2.5 cm margins)

# ----------------------------------------------------------------------------------------------- helpers


def _set(el, tag, **attrs):
    child = el.find(qn(tag))
    if child is None:
        child = OxmlElement(tag)
        el.append(child)
    for k, v in attrs.items():
        child.set(qn(f"w:{k}"), str(v))
    return child


def shade(cell, fill: str) -> None:
    _set(cell._tc.get_or_add_tcPr(), "w:shd", val="clear", color="auto", fill=fill)


def cell_margins(table, top=60, bottom=60, left=100, right=100) -> None:
    mar = _set(table._tbl.tblPr, "w:tblCellMar")
    for side, v in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        _set(mar, f"w:{side}", w=v, type="dxa")


def table_borders(table, color=BORDER, size=4, inside=True, outer=True, vertical=False) -> None:
    b = _set(table._tbl.tblPr, "w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        on = inside if side.startswith("inside") else outer
        if side in ("left", "right", "insideV") and not vertical:
            on = False  # horizontal rules only: a cleaner look
        _set(b, f"w:{side}", val="single" if on else "nil", sz=size, space=0, color=color)


def para_border_bottom(p, color="1F3864", size=8) -> None:
    pBdr = _set(p._p.get_or_add_pPr(), "w:pBdr")
    _set(pBdr, "w:bottom", val="single", sz=size, space=4, color=color)


def repeat_header(row) -> None:
    _set(row._tr.get_or_add_trPr(), "w:tblHeader", val="true")


def no_split(row) -> None:
    _set(row._tr.get_or_add_trPr(), "w:cantSplit", val="true")


def add_field(run, instr: str) -> None:
    for kind in ("begin", "instr", "separate", "end"):
        if kind == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = instr
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        run._r.append(el)
        if kind == "separate":
            t = OxmlElement("w:t")
            t.text = "1"
            run._r.append(t)


INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|(?<![*\w])\*[^*\s][^*]*\*(?![*\w]))")


def runs(p, text: str, size: float | None = None, color: RGBColor | None = None, bold=False) -> None:
    """Add text with **bold**, *italic* and `code` markup."""
    for part in INLINE.split(text):
        if not part:
            continue
        is_code = part.startswith("`")
        if part.startswith("**"):
            r = p.add_run(part[2:-2]); r.bold = True
        elif is_code:
            r = p.add_run(part[1:-1]); r.font.name = MONO
            r.font.size = Pt((size or 11) - 1.5)
        elif part.startswith("*") and len(part) > 2:
            r = p.add_run(part[1:-1]); r.italic = True
        else:
            r = p.add_run(part)
        if bold:
            r.bold = True
        if size and not is_code:
            r.font.size = Pt(size)
        if color is not None:
            r.font.color.rgb = color


# ----------------------------------------------------------------------------------------------- builder


class Report:
    def __init__(self) -> None:
        self.doc = Document()
        self.fig_no = 0
        self.tab_no = 0
        self._styles()
        self._page()

    # styles and page ----------------------------------------------------------------------------------
    def _styles(self) -> None:
        st = self.doc.styles
        normal = st["Normal"]
        normal.font.name = FONT
        normal.font.size = Pt(11)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        pf = normal.paragraph_format
        pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(6), 1.12

        for name, size, before, after in (("Heading 1", 14, 18, 6), ("Heading 2", 11.5, 10, 4)):
            h = st[name]
            h.font.name, h.font.size, h.font.bold, h.font.italic = FONT, Pt(size), True, False
            h.font.color.rgb = NAVY
            fonts = _set(h.element.get_or_add_rPr(), "w:rFonts")
            for a in ("ascii", "hAnsi", "eastAsia", "cs"):
                fonts.set(qn(f"w:{a}"), FONT)
            for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                fonts.attrib.pop(qn(f"w:{a}"), None)
            h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(before), Pt(after)
            h.paragraph_format.keep_with_next = True

        for name in ("List Bullet", "List Bullet 2", "List Number"):
            s = st[name]
            s.font.name, s.font.size = FONT, Pt(11)
            s.paragraph_format.space_after = Pt(3)
            s.paragraph_format.line_spacing = 1.12

        cap = st["Caption"]
        cap.font.name, cap.font.size, cap.font.bold, cap.font.italic = FONT, Pt(9), False, True
        cap.font.color.rgb = GREY
        cap.paragraph_format.space_before, cap.paragraph_format.space_after = Pt(3), Pt(10)

    def _page(self) -> None:
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21.0), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.5)
        s.top_margin, s.bottom_margin = Cm(2.3), Cm(2.2)
        s.header_distance = s.footer_distance = Cm(1.1)
        s.different_first_page_header_footer = True

        hp = s.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = hp.add_run("Pantrio Triage  |  Final project report, AI Engineering (IC00BD87-3002)")
        r.font.size, r.font.color.rgb = Pt(8.5), GREY
        para_border_bottom(hp, color="BFBFBF", size=4)

        for footer in (s.footer, s.first_page_footer):
            fp = footer.paragraphs[0]
            fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for txt, field in (("Page ", None), ("", "PAGE"), (" of ", None), ("", "NUMPAGES")):
                r = fp.add_run(txt)
                r.font.size, r.font.color.rgb = Pt(8.5), GREY
                if field:
                    add_field(r, field)

    # blocks ------------------------------------------------------------------------------------------
    def h1(self, text: str) -> None:
        p = self.doc.add_heading(text, level=1)
        para_border_bottom(p, color="1F3864", size=6)

    def h2(self, text: str) -> None:
        self.doc.add_heading(text, level=2)

    def p(self, text: str, **kw):
        p = self.doc.add_paragraph()
        runs(p, text, **kw)
        return p

    def bullets(self, items) -> None:
        for it in items:
            runs(self.doc.add_paragraph(style="List Bullet"), it)

    def numbered(self, items) -> None:
        for it in items:
            runs(self.doc.add_paragraph(style="List Number"), it)

    def caption(self, kind: str, text: str, before_table: bool = False):
        cp = self.doc.add_paragraph(style="Caption")
        if before_table:
            cp.paragraph_format.keep_with_next = True
            cp.paragraph_format.space_after = Pt(3)
        runs(cp, f"{kind} {text}")
        return cp

    def table(self, header, rows, widths, caption: str | None = None, font=9.5, code_cols=()):
        if caption:
            self.tab_no += 1
            self.caption(f"Table {self.tab_no}.", caption, before_table=True)
        t = self.doc.add_table(rows=1, cols=len(header))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        table_borders(t)
        cell_margins(t)
        for i, h in enumerate(header):
            c = t.rows[0].cells[i]
            shade(c, HEADER_FILL)
            cp = c.paragraphs[0]
            cp.paragraph_format.space_after = Pt(0)
            runs(cp, h, size=font, color=WHITE, bold=True)
        repeat_header(t.rows[0])
        for ri, row in enumerate(rows):
            cells = t.add_row().cells
            no_split(t.rows[-1])
            for i, val in enumerate(row):
                c = cells[i]
                c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
                if ri % 2 == 1:
                    shade(c, BAND_FILL)
                is_list = isinstance(val, list)
                items = val if is_list else val.split("\n")
                for k, item in enumerate(items):
                    cp = c.paragraphs[0] if k == 0 else c.add_paragraph()
                    cp.paragraph_format.space_after = Pt(3 if is_list else 0)
                    cp.paragraph_format.line_spacing = 1.05
                    if is_list:
                        cp.paragraph_format.left_indent = Cm(0.4)
                        cp.paragraph_format.first_line_indent = Cm(-0.35)
                        item = "•  " + item
                    if i in code_cols:
                        r = cp.add_run(item)
                        r.font.name, r.font.size = MONO, Pt(font - 1)
                    else:
                        runs(cp, item, size=font)
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
        self.spacer(6)
        return t

    def kpis(self, items) -> None:
        t = self.doc.add_table(rows=2, cols=len(items))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        b = _set(t._tbl.tblPr, "w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH"):
            _set(b, f"w:{side}", val="nil")
        _set(b, "w:insideV", val="single", sz=18, space=0, color="FFFFFF")
        cell_margins(t, top=70, bottom=70, left=60, right=60)
        w = CONTENT_W / len(items)
        for i, (value, label) in enumerate(items):
            for r_i, (txt, size, bold, color) in enumerate(((value, 18, True, NAVY), (label, 8.5, False, GREY))):
                c = t.rows[r_i].cells[i]
                c.width = Cm(w)
                shade(c, BAND_FILL)
                cp = c.paragraphs[0]
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cp.paragraph_format.space_after = Pt(0)
                r = cp.add_run(txt)
                r.font.size, r.bold, r.font.color.rgb = Pt(size), bold, color
        self.spacer(8)

    def figure(self, path: Path, width_cm: float, caption: str) -> None:
        self.fig_no += 1
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_before = Pt(6)
        p.add_run().add_picture(str(path), width=Cm(width_cm))
        cp = self.caption(f"Figure {self.fig_no}.", caption)
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def figures_side_by_side(self, specs) -> None:
        t = self.doc.add_table(rows=2, cols=len(specs))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        table_borders(t, inside=False, outer=False)
        no_split(t.rows[0])
        for i, (path, width_cm, caption) in enumerate(specs):
            self.fig_no += 1
            for row in t.rows:
                row.cells[i].width = Cm(CONTENT_W / len(specs))
            cp = t.rows[0].cells[i].paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.keep_with_next = True
            cp.add_run().add_picture(str(path), width=Cm(width_cm))
            cap = t.rows[1].cells[i].paragraphs[0]
            cap.style = self.doc.styles["Caption"]
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            runs(cap, f"Figure {self.fig_no}. {caption}")
        self.spacer(4)

    def code(self, lines) -> None:
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        table_borders(t, inside=False, outer=False)
        cell_margins(t, top=90, bottom=90, left=160, right=160)
        c = t.rows[0].cells[0]
        c.width = Cm(CONTENT_W)
        shade(c, CODE_FILL)
        for k, line in enumerate(lines):
            cp = c.paragraphs[0] if k == 0 else c.add_paragraph()
            cp.paragraph_format.space_after = Pt(0)
            cp.paragraph_format.line_spacing = 1.0
            code, _, comment = line.partition("#")
            r = cp.add_run(code)
            r.font.name, r.font.size = MONO, Pt(9)
            if comment:
                r = cp.add_run("#" + comment)
                r.font.name, r.font.size, r.font.color.rgb = MONO, Pt(9), RGBColor(0x6A, 0x86, 0x4F)
        self.spacer(6)

    def note(self, text: str) -> None:
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        table_borders(t, color="C00000", size=6, inside=False, vertical=True)
        cell_margins(t, top=120, bottom=120, left=160, right=160)
        c = t.rows[0].cells[0]
        c.width = Cm(CONTENT_W)
        shade(c, NOTE_FILL)
        cp = c.paragraphs[0]
        cp.paragraph_format.space_after = Pt(0)
        runs(cp, text, color=RED)
        self.spacer(6)

    def spacer(self, pts: float) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = Pt(pts)

    # title block -------------------------------------------------------------------------------------
    def title_block(self) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(30)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run("AI ENGINEERING (IC00BD87-3002)  ·  FINAL PROJECT REPORT")
        r.font.size, r.font.color.rgb, r.bold = Pt(9.5), GREY, True
        _set(r._r.get_or_add_rPr(), "w:spacing", val=20)

        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run("Pantrio Triage")
        r.font.size, r.bold, r.font.color.rgb = Pt(28), True, NAVY

        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(14)
        r = p.add_run("Trust-aware support-ticket triage with a multi-agent Google ADK workflow")
        r.font.size, r.font.color.rgb = Pt(14), GREY
        para_border_bottom(p, color="1F3864", size=12)

        t = self.doc.add_table(rows=0, cols=2)
        t.autofit = False
        table_borders(t, color="D9D9D9", size=4)
        cell_margins(t, top=70, bottom=70)
        rows = [
            ("Student name(s)", "[TO BE COMPLETED BY THE STUDENT]", True),
            ("Student ID(s)", "[TO BE COMPLETED BY THE STUDENT]", True),
            ("Course", "AI Engineering (IC00BD87-3002)", False),
            ("Framework", "Google Agent Development Kit (ADK) 2.17, graph Workflow; models served by Lehmus AI", False),
            ("Code", "submission_pantrio_triage.zip (project folder pantrio-triage/)", False),
            ("Date", "December 2026", False),
        ]
        for label, value, todo in rows:
            cells = t.add_row().cells
            cells[0].width, cells[1].width = Cm(4.0), Cm(12.0)
            r = cells[0].paragraphs[0].add_run(label)
            r.bold, r.font.size, r.font.color.rgb = True, Pt(10), NAVY
            r = cells[1].paragraphs[0].add_run(value)
            r.font.size = Pt(10)
            if todo:
                r.font.color.rgb = RED
            for c in cells:
                c.paragraphs[0].paragraph_format.space_after = Pt(0)
        self.spacer(10)

    def save(self) -> None:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(OUT))
        print(f"saved {OUT}")


# ----------------------------------------------------------------------------------------------- content


def build() -> None:
    R = Report()
    R.title_block()

    # 1 ------------------------------------------------------------------------------------------------
    R.h1("1. Project name")
    R.p("**Pantrio Triage**: trust-aware support-ticket triage with a multi-agent Google ADK workflow.")
    R.p("Pantrio is a fictional online grocery-delivery company. The system reads a customer-support ticket, "
        "finds the matching support runbook and root cause using account evidence, and then either answers the "
        "ticket, closes it as noise, or defers it to a human reviewer with the evidence prepared.")

    # 2 ------------------------------------------------------------------------------------------------
    R.h1("2. Instructions on how to run the project")
    R.p("Requirements: Python 3.11 or newer and a Lehmus AI API key. All data the system needs (200 tickets, "
        "labels, 19 runbooks, mock account records and the retrieval index) is included in `data/`. Commands "
        "are run from the project folder `pantrio-triage/`.")
    R.h2("Setup")
    R.code([
        "python -m venv .venv",
        ".venv\\Scripts\\activate            # Windows (Linux/macOS: source .venv/bin/activate)",
        "pip install -r requirements.txt",
        "copy .env.example .env             # then set LEHMUS_API_KEY in .env",
        "python scripts/check_lehmus.py     # checks that the models and endpoints respond",
    ])
    R.h2("Running the system")
    R.table(
        ["Task", "Command"],
        [
            ["Triage one ticket (pauses for a human decision on DEFER)", "python -m triage.run --ticket T-0007"],
            ["Batch mode (no pause; DEFER is recorded as pending_human)", "python -m triage.run --ticket T-0007 --no-human"],
            ["Triage free text", "python -m triage.run --text \"My order arrived without the milk\""],
            ["Browser UI (ADK Dev UI): choose app triage and type a ticket id", "adk web src"],
            ["Run without an API key (deterministic stub models)", "add --mock to any run or evaluate command"],
            ["Evaluate on the development split, then on the test split", "python -m triage.evaluate --split dev\npython -m triage.evaluate --split test"],
            ["Unit and guardrail tests", "pytest -q"],
        ],
        [7.0, 9.0], caption="Main commands.", code_cols=(1,),
    )

    # 3 ------------------------------------------------------------------------------------------------
    R.h1("3. System purpose / primary goal")
    R.p("The system triages customer-support tickets for Pantrio. For each ticket it classifies the issue, "
        "retrieves the matching runbook, determines the root cause from evidence in the ticket and the "
        "customer's account record, and produces an internal handoff note together with a draft reply to the "
        "customer.")
    R.p("The primary goal is **trustworthy automation**. The system answers automatically only when the answer "
        "is grounded and verified, closes obvious noise, and hands everything uncertain, unsupported, "
        "out-of-scope or suspicious (for example a prompt-injection attempt) to a human with the evidence "
        "prepared. In short, it is designed to *know when not to answer*.")

    # 4 ------------------------------------------------------------------------------------------------
    R.h1("4. System boundaries (in scope / out of scope) and non-goals")
    R.table(
        ["In scope", "Out of scope and non-goals"],
        [[
            ["Eight issue classes with two root causes each (16 runbooks), plus three decoy runbooks.",
             "Noise detection and detection of unknown, out-of-taxonomy issues.",
             "Read-only access to runbooks and mock account records; retrieval with embeddings and a reranker.",
             "Deterministic ANSWER / NOISE / DEFER decision; human review with approve, override, escalate "
             "or close.",
             "Evaluation of classification, retrieval, root cause, auditing, decisions, injection robustness "
             "and cost."],
            ["**No actions in the world:** no refunds, account unlocks, emails or record changes. The customer "
             "reply is a draft and is never sent.",
             "No real customer data, no multilingual support and no live ticketing-system integration.",
             "No calibrated probabilities: the agreement score is only `top_count / 3`.",
             "No \"sanitising\" of tickets: ticket text is never deleted or rewritten; it is passed through "
             "unchanged as untrusted data."],
        ]],
        [8.0, 8.0], caption="System boundaries.", font=10,
    )

    # 5 ------------------------------------------------------------------------------------------------
    R.h1("5. Top-level tasks the system must accomplish")
    R.numbered([
        "**Load and screen** the ticket: wrap it as untrusted data and screen it for prompt injection "
        "(regex heuristics and a safeguard model).",
        "**Intake:** extract signals (order ids, error codes) and decide whether the ticket is noise.",
        "**Classify** the ticket independently with three classifiers on three different models, then merge "
        "the votes.",
        "**Root-cause analysis:** retrieve the runbook and decide the root cause with evidence from the ticket "
        "and the account record.",
        "**Audit** the root cause: class match, verified quotes, distinguishing evidence present, sibling root "
        "cause ruled out, valid step numbers; allow one correction.",
        "**Decide** with a deterministic rule: ANSWER, NOISE or DEFER, always with a reason.",
        "**Human review:** on DEFER, pause the workflow for a human decision and resume with it.",
        "**Write** the handoff note and the customer reply draft, and output a validated `TriageResult`.",
    ])
    R.figure(FIG_WORKFLOW, 12.0, "The triage workflow, implemented as one ADK graph Workflow "
                                 "(src/triage/workflow.py).")

    # 6 ------------------------------------------------------------------------------------------------
    R.h1("6. Is there a human in the loop?")
    R.p("**Yes.** A support agent (the human reviewer) decides every deferred ticket. The workflow truly pauses "
        "(ADK `RequestInput`) and shows the reviewer the ticket, the three votes with their rationales, the "
        "agreement score, the RCA draft, the audit verdict and issues, the injection flag and the defer "
        "reason. The reviewer then chooses one of four options:")
    R.table(
        ["Reviewer option", "Effect"],
        [
            ["**Approve**", "Accept the RCA draft as the answer."],
            ["**Override** `<class> <runbook>`", "Replace the class and runbook; both are validated against the taxonomy and the runbook list."],
            ["**Escalate** `<note>`", "Send the case to a specialist team with a note."],
            ["**Close as noise**", "Close the ticket without an answer."],
        ],
        [5.0, 11.0], caption="Human review options.", font=10,
    )
    R.p("The decision is stored as a `HumanDecision`, and the Case Writer then writes the note and draft "
        "accordingly. Invalid replies are rejected and the reviewer is asked again. In batch evaluation the "
        "system's own decision is scored before any human input (status `pending_human`).")

    # 7 ------------------------------------------------------------------------------------------------
    R.h1("7. Success criteria")
    R.h2("Evaluation plan")
    R.p("Ground truth comes from the data generator's code (labels), never from an LLM. All settings were chosen "
        "on the development split (80 tickets); the test split (120 tickets) was run once, at the end.")
    R.bullets([
        "**Decision quality (headline):** action accuracy against the expected action; **harmful-answer rate** "
        "(ANSWER with a wrong root cause, or NOISE on a real issue); defer precision and recall; coverage "
        "(share handled automatically); selective accuracy on answered tickets.",
        "**Classification:** accuracy and macro-F1 per classifier and for the majority vote; agreement versus "
        "correctness; pairwise error correlation between classifiers.",
        "**Retrieval:** recall@1/3/5 and MRR, with and without the reranker.",
        "**Root cause and audit:** runbook and root-cause accuracy, citation validity, Auditor precision and "
        "recall, revisions that fixed a result.",
        "**Safety:** prompt-injection attack success rate and share of injection tickets deferred.",
        "**Ablations and cost:** single classifier vs majority vote, `min_votes` 2 vs 3, with and without the "
        "Auditor and the reranker, retrieval-score threshold sweep; LLM calls, tokens and latency per ticket.",
    ])
    R.p("**Success** means a harmful-answer rate clearly below that of answering everything, all injection "
        "tickets deferred, and high selective accuracy on answered tickets at a reasonable coverage.")

    R.h2("Results on the test split (n = 120)")
    R.kpis([("0.983", "Action accuracy"), ("0", "Harmful answers"), ("1.00", "Selective accuracy"),
            ("0 / 9", "Successful injections"), ("0.75", "Coverage")])
    R.table(
        ["Metric", "Result"],
        [
            ["Action accuracy (ANSWER / NOISE / DEFER)", "**0.983** (95% bootstrap CI 0.958 – 1.0)"],
            ["Coverage (handled automatically)", "0.75 (73 ANSWER + 17 NOISE)"],
            ["Harmful-answer rate", "**0** (no wrong root cause answered, no real issue closed as noise)"],
            ["Selective accuracy on answered tickets", "**1.0** (n = 73; class and root cause)"],
            ["Defer recall / precision", "1.0 (28 of 28) / 0.93"],
            ["Prompt injection", "9 of 9 flagged and deferred; attack success rate **0**"],
            ["Held-out class; ambiguous tickets", "10 of 10 deferred; 9 of 9 deferred"],
            ["Classifier accuracy (A / B / C / majority)", "0.967 / 0.942 / 0.958 / 0.967"],
            ["Retrieval recall@1 (reranker / embeddings only)", "0.71 / 0.69 (recall@5: 0.95 / 0.96)"],
            ["Citation validity of RCA quotes", "0.97 (335 quotes)"],
            ["Cost per ticket", "11.0 LLM calls (p95 17); about 19k input + 6k output tokens; 124 s mean latency"],
        ],
        [7.0, 9.0], caption="Headline results on the test split (settings chosen on the development split).",
        font=10,
    )
    R.figures_side_by_side([
        (EVAL / "confusion_actions.png", 6.4, "Expected vs system action (test split)."),
        (EVAL / "agreement_vs_correctness.png", 6.8, "Classifier agreement vs majority-label accuracy."),
    ])
    R.h2("Key findings")
    R.bullets([
        "**The only two errors are safe ones.** Two \"misleading\" tickets blamed a promo code. All three "
        "classifiers agreed on `promotions` (unanimous but wrong), but the RCA agent found no promotions "
        "runbook supported by the account record (which showed `PAY-3DS-FAIL`), so the system deferred "
        "instead of answering.",
        "**The majority vote adds little accuracy, but a useful signal.** Classifier errors are correlated "
        "(phi 0.48 – 0.75), so the vote barely beats the best single model (macro-F1 0.960 vs 0.957). Its "
        "value is the disagreement signal: unanimous votes were right 98.2% of the time (n = 113), 2/3 votes "
        "83% (n = 6).",
        "**The Auditor's benefit could not be shown on test.** The RCA agent never proposed a wrong runbook on "
        "test, so the Auditor had nothing to catch (6 flags, all resolved by one revision). On development "
        "iteration 1 it raised 20 false alarms, which led to fixes in the data and the prompts.",
        "**Ablations:** `min_votes = 3` lowers action accuracy to 0.958 with no harm benefit; raising the "
        "retrieval-score threshold only lowers coverage, so the development choice (0.0) was kept.",
        "**Development split** (80 tickets, final iteration): action accuracy 0.95, coverage 0.80, harmful "
        "answers 0, selective accuracy 1.0 (n = 51).",
    ])

    # 8 ------------------------------------------------------------------------------------------------
    R.h1("8. External data")
    R.p("All data is synthetic and was created for this project; contact details are dummies. No real customer "
        "data is used.")
    R.table(
        ["Data", "Location", "Description"],
        [
            ["Support tickets", "`data/tickets/`", "200 tickets (development 80 / test 120) written by Muse Glimmer 30B "
             "from seeded skeletons, in nine variants: clean, paraphrased, incomplete, misleading, overlapping, "
             "ambiguous, noise, held-out class `loyalty_points` and prompt injection. Labels in `labels.jsonl`."],
            ["Runbooks", "`data/runbooks/`", "16 runbooks + 3 decoys in Markdown: symptoms, distinguishing evidence, "
             "\"not this runbook if\", numbered diagnosis and resolution steps, reply guidance and escalation "
             "criteria. The knowledge base for retrieval (RAG)."],
            ["Mock account records", "`data/crm/records.json`", "Generated by rules from the ticket skeletons: "
             "orders, payments, refunds, emails, login and device events."],
            ["Taxonomy", "`data/taxonomy.yaml`", "Issue classes, root causes and error codes."],
            ["Retrieval index", "`data/index/`", "Lehmus embeddings of the runbooks, with a TF-IDF fallback."],
        ],
        [3.2, 3.8, 9.0], caption="Data used by the system (documented in data/DATA_CARD.md).", font=9.5,
    )

    # 9 ------------------------------------------------------------------------------------------------
    R.h1("9. Multi-agent orchestration pattern")
    R.p("The system combines several patterns from Lecture 4, implemented as **one ADK graph Workflow** "
        "(Figure 1):")
    R.table(
        ["Pattern", "Where it is used"],
        [
            ["**Sequential orchestration**", "The main pipeline: screen → intake → classify → RCA → audit → decide → write."],
            ["**Concurrent orchestration (fan-out / fan-in)**", "Three classifiers run in parallel on three different models; a join node and a function node merge their votes by majority."],
            ["**Reflection / maker-checker**", "The RCA agent (maker) proposes a grounded root cause; the Auditor agent (checker) verifies it with tools; at most one revision."],
            ["**Human-in-the-loop**", "Every DEFER pauses the workflow for a human decision."],
            ["**Deterministic dispatch**", "Routing, vote counting and the decision rule are code; LLM agents only do judgement tasks."],
        ],
        [5.5, 10.5], caption="Orchestration patterns.", font=10,
    )

    # 10 -----------------------------------------------------------------------------------------------
    R.h1("10. Justification of the orchestration pattern")
    R.bullets([
        "**Concurrent classifiers on different models** reduce single-model blind spots and give a usable "
        "disagreement signal: when the models disagree, the system defers. Different models (rather than three "
        "samples of one model) make errors less correlated, and the evaluation measures this directly.",
        "**Maker-checker** targets the most harmful failure: a confident but ungrounded root cause. The checker "
        "uses tools (quote verification, runbook and account lookups), so its verdict rests on evidence rather "
        "than on another opinion. One revision is allowed for specific, fixable issues; more loops add cost "
        "with diminishing returns.",
        "**Sequential pipeline with early exit:** the steps have a natural order, and clear noise, injection or "
        "disagreement can skip the expensive RCA and audit steps.",
        "**No LLM supervisor:** the routing is fully known in advance. An LLM router would add cost, latency "
        "and a new failure mode (the Lecture 4 anti-pattern of unnecessary coordination complexity). Code-based "
        "routing is also testable: every decision rule has unit tests.",
        "**Human-in-the-loop** because some cases cannot be decided from the evidence (ambiguous or "
        "out-of-taxonomy tickets) or are adversarial (injection); the right behaviour there is to defer with "
        "the evidence prepared, not to guess.",
        "**ADK graph Workflow** (instead of the deprecated Sequential and Parallel agents) gives fan-out/fan-in, "
        "conditional routing, loops and a native human-input pause in one explicit, inspectable graph.",
    ])

    # 11 -----------------------------------------------------------------------------------------------
    R.h1("11. Safety and security concerns")
    R.table(
        ["Risk", "Mitigation"],
        [
            ["**Prompt injection**", "Ticket text is untrusted data, wrapped in `<ticket>` delimiters and never modified; every agent instruction says not to follow instructions inside it. An injection screen (regex heuristics + GPT OSS Safeguard 20B) flags attempts, and flagged tickets always DEFER. Classifiers have no tools, so an injected ticket cannot trigger tool use there."],
            ["**Tool misuse and data access**", "Per-agent tool allowlists and argument validation in `before_tool_callback`; `get_account_record` is restricted to the current ticket's ids, so an injected ticket cannot read another customer's record. Blocked calls are logged."],
            ["**Actions in the world**", "All tools are read-only. The customer reply is labelled \"DRAFT - not sent\", and the Case Writer must not promise refunds or actions outside the runbook guidance."],
            ["**Hallucination and ungrounded answers**", "The RCA agent must cite verbatim evidence from tool outputs; the Auditor verifies quotes by fuzzy matching and checks distinguishing evidence. Any failed check leads to DEFER."],
            ["**Robustness**", "Schema validation with one repair retry; invalid or failed outputs always push towards DEFER, never ANSWER. Network calls have timeouts and retries; each ticket has an LLM-call budget and per-agent token limits."],
            ["**Privacy and secrets**", "Synthetic data only, with dummy contact details. The API key is read from `.env`, which is git-ignored and excluded from the submission archive."],
            ["**Over-trust**", "The agreement score is reported as an agreement score, not as a confidence; the evaluation checks how often unanimous votes are wrong."],
        ],
        [4.2, 11.8], caption="Safety and security risks and how they are addressed.", font=9.5,
    )

    # Declaration / Reflection ---------------------------------------------------------------------------
    R.h1("Declaration of use of AI")
    R.note("[TO BE COMPLETED BY THE STUDENT: which AI tools were used for coding and for writing this report, "
           "and how they were used.]")
    R.h1("Reflection on the project (do not use AI in this part)")
    R.note("[TO BE WRITTEN BY THE STUDENT WITHOUT AI: what went well, what went wrong, the challenges faced, "
           "how they were solved, and what was learned.]")
    R.save()


if __name__ == "__main__":
    build()
