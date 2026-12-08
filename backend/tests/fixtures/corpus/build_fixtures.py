"""Build small synthetic drilling documents for assistant capability tests; no field data."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from docx import Document as WordDocument
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent
FONT_DIR = Path(__file__).parents[3] / "src" / "drillai" / "assets" / "fonts"
PDF_FONT = FONT_DIR / "DejaVuSans.ttf"


def _register_font() -> None:
    if "FixtureSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("FixtureSans", str(PDF_FONT)))


def _pdf(path: Path, pages: list[list[str]]) -> None:
    _register_font()
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=letter, pageCompression=0)
    document.setTitle(path.stem)
    for lines in pages:
        document.setFont("FixtureSans", 12)
        y = 740
        for line in lines:
            document.drawString(48, y, line)
            y -= 24
        document.showPage()
    document.save()
    path.write_bytes(output.getvalue())


def build_program_pdf() -> None:
    _pdf(
        ROOT / "program_well_A.pdf",
        [
            [
                "Synthetic Drilling Program - Well Alpha",
                "Revision A | 8.5 in hole section",
                "Planned total depth: 3,100 m MD",
                "This document contains synthetic planning data only.",
            ],
            [
                "Hole sections table",
                "Section | Hole size | Mud weight window",
                "Surface | 17 1/2 in | 9.0 to 10.0 ppg",
                "Intermediate | 12 1/4 in | 10.5 to 11.0 ppg",
                "The 12 1/4 in hole section mud weight is 10.8 ppg.",
                "Planned TVD at section end is 2,450 m.",
            ],
            [
                "Casing program",
                "9 5/8 in casing, 47 lb/ft, synthetic grade K-55.",
                "Hole section table: 12 1/4 in, 10.8 ppg, TVD 2,450 m.",
                "All values are synthetic examples and not for field use.",
            ],
        ],
    )


def build_procedure() -> None:
    document = WordDocument()
    document.add_heading("Synthetic Tripping Procedure", level=1)
    document.add_paragraph(
        "Scope: controlled tripping from the 12 1/4 in hole section. The objective is to maintain "
        "well control while monitoring the string and the active fluid volume."
    )
    document.add_paragraph(
        "Responsible: Driller. Hold point: perform a flow check before continuing, record the "
        "observation, and obtain confirmation from the responsible driller."
    )
    document.add_paragraph(
        "1. Confirm the planned trip sheet, verify the active string, and check that the correct "
        "synthetic section and depth references are displayed."
    )
    document.add_paragraph(
        "2. Reduce speed and monitor fill volume during the trip, recording any difference from "
        "the planned displacement in the trip sheet."
    )
    document.add_paragraph(
        "3. Hold point: perform a 10 minute flow check, record observations, and tell the "
        "responsible driller before resuming the next step."
    )
    document.add_paragraph(
        "4. Resume only after the responsible driller confirms stable conditions and the recorded "
        "flow check has been reviewed."
    )
    document.save(ROOT / "procedure_tripping.docx")


def build_workbook() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Casing tally"
    sheet.append(["Joint number", "Length (m)", "OD (in)", "ID (in)"])
    sheet.append([1, 12.2, 9.625, 8.535])
    sheet.append([2, 12.1, 9.625, 8.535])
    sheet.append([3, 12.3, 9.625, 8.535])
    workbook.save(ROOT / "casing_tally.xlsx")


def build_scanned_pdf() -> None:
    font = ImageFont.truetype(str(FONT_DIR / "DejaVuSans.ttf"), 26)
    image = Image.new("RGB", (1400, 1800), "white")
    draw = ImageDraw.Draw(image)
    lines = [
        "Synthetic Drilling Program",
        "Program for the 12 1/4 in hole section.",
        "The mud weight window is 10.5 to 11.0 ppg.",
        "Planned mud weight is 10.8 ppg.",
        "Synthetic test fixture; not field data.",
    ]
    y = 180
    for line in lines:
        draw.text((100, y), line, font=font, fill="black")
        y += 100
    png = BytesIO()
    image.save(png, format="PNG", dpi=(200, 200))
    output = BytesIO()
    _register_font()
    pdf = canvas.Canvas(output, pagesize=letter)
    pdf.drawImage(ImageReader(BytesIO(png.getvalue())), 0, 0, width=letter[0], height=letter[1])
    pdf.showPage()
    pdf.save()
    (ROOT / "scanned_program.pdf").write_bytes(output.getvalue())


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    build_program_pdf()
    build_procedure()
    build_workbook()
    (ROOT / "standard_clauses.txt").write_text(
        "Synthetic drilling equipment standard\n"
        "5.3.1 The pressure rating shall be at least 5,000 psi.\n"
        "5.3.2 The temperature limit shall not exceed 120 deg C.\n"
        "5.3.3 The inspection interval shall be recorded.\n",
        encoding="utf-8",
    )
    (ROOT / "program_well_A_rev_b.txt").write_text(
        "Synthetic Drilling Program - Well Alpha, Rev B\n"
        "12 1/4 in hole section mud weight is 11.2 ppg.\n"
        "This revision intentionally conflicts with synthetic Revision A.\n",
        encoding="utf-8",
    )
    (ROOT / "persian_program.txt").write_text(
        "برنامه حفاری مصنوعی - چاه آلفا\n"
        "مقطع چاه ۱۲ ۱/۴ اینچ، وزن گل ۱۰٫۸ ppg و عمق ۲۴۵۰ متر است.\n"
        "این داده‌ها ساختگی هستند و برای عملیات واقعی نیستند.\n",
        encoding="utf-8",
    )
    build_scanned_pdf()
    for fixture in ROOT.iterdir():
        if fixture.is_file() and fixture.stat().st_size >= 200_000:
            raise RuntimeError(f"fixture exceeds 200 KB: {fixture.name}")


if __name__ == "__main__":
    main()
