"""Synthetic PDF fixtures built with ReportLab (original mathematical examples, zero copyrighted text)."""

from __future__ import annotations

from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


@pytest.fixture
def synthetic_math_pdf(tmp_path: Path) -> Path:
    """Create a 2-page synthetic A4 PDF with headings, theorem, prose, scripts, underline, inference rule, and vector diagram."""
    pdf_path = tmp_path / "synthetic.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4  # 595 x 842

    # --- Page 1: Running header/footer, Chapter 1, Section 1.1, Definition 1.1.1, scripts, underline ---
    c.setFont("Times-Roman", 10)
    c.drawCentredString(w / 2, h - 55, "1. Synthetic Categories")

    c.setFont("Times-Bold", 14)
    c.drawString(57, h - 84, "Chapter 1")
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(w / 2, h - 132, "SYNTHETIC CATEGORIES")

    c.setFont("Times-Bold", 14)
    c.drawString(57, h - 180, "1.1 Basic Objects and Morphisms")

    c.setFont("Times-Roman", 12)
    c.drawString(57, h - 210, "Consider a morphism f: a")
    c.setFont("Symbol", 12)
    c.drawString(182, h - 210, "\xae")  # arrowright in Symbol encoding
    c.setFont("Times-Roman", 12)
    c.drawString(196, h - 210, "b and composition g")
    c.setFont("Symbol", 12)
    c.drawString(295, h - 210, "\xb0")  # degree/circ
    c.setFont("Times-Roman", 12)
    c.drawString(303, h - 210, "f with identity id")
    c.drawString(388, h - 213, "a")  # -3pt subscript!
    c.drawString(395, h - 210, "and X")
    c.drawString(424, h - 207, "2")  # +3pt superscript!
    c.drawString(431, h - 210, ".")

    # Underlined identifier
    c.drawString(57, h - 235, "Let X be underlined.")
    c.setLineWidth(0.8)
    c.line(76, h - 237, 86, h - 237)

    # Definition 1.1.1
    c.setFont("Times-Bold", 12)
    c.drawString(57, h - 270, "1.1.1 Definition")
    c.setFont("Times-Italic", 12)
    c.drawString(145, h - 270, "A synthetic pair (A, B) satisfies A = B.")

    # Proof with QED diamond
    c.setFont("Times-Bold", 12)
    c.drawString(57, h - 300, "Proof")
    c.setFont("Times-Roman", 12)
    c.drawString(92, h - 300, "Immediate by definition.")
    c.setFont("Symbol", 12)
    c.drawString(215, h - 300, "\xa8")  # blacklozenge/diamond in Symbol

    # Inference rule using underscores
    c.setFont("Times-Roman", 12)
    c.drawString(180, h - 360, "G |- x : A      G |- y : B")
    c.drawString(120, h - 375, "(pair)   _______________________")
    c.drawString(195, h - 395, "G |- <x, y> : A x B")

    # Running footer
    c.setFont("Times-Roman", 12)
    c.drawCentredString(w / 2, h - 802, "1")
    c.showPage()

    # --- Page 2: Vector commutative square diagram ---
    c.setFont("Times-Roman", 10)
    c.drawCentredString(w / 2, h - 55, "1. Synthetic Categories")

    c.setFont("Times-Roman", 12)
    c.drawString(57, h - 100, "The following synthetic diagram commutes:")

    # Nodes: A (140, 150), B (230, 150), C (140, 220), D (230, 220) in top-down coords
    c.drawString(138, h - 150, "A")
    c.drawString(228, h - 150, "B")
    c.drawString(138, h - 220, "C")
    c.drawString(228, h - 220, "D")

    # Labels
    c.drawString(182, h - 138, "f")
    c.drawString(182, h - 232, "g")
    c.drawString(128, h - 186, "h")
    c.drawString(238, h - 186, "k")

    # Filled 1pt arrow shafts + filled arrowhead polygons (matching Word 5.1 Distiller geometry!)
    c.setFillColorRGB(0, 0, 0)
    # Top horizontal: A -> B (x=154..218, y=146 top-down)
    c.rect(154, h - 147, 64, 1, stroke=0, fill=1)
    # Arrowhead at (218, 146)
    p = c.beginPath()
    p.moveTo(214, h - 143)
    p.lineTo(218, h - 146.5)
    p.lineTo(214, h - 150)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    # Bottom horizontal: C -> D
    c.rect(154, h - 217, 64, 1, stroke=0, fill=1)
    p = c.beginPath()
    p.moveTo(214, h - 213)
    p.lineTo(218, h - 216.5)
    p.lineTo(214, h - 220)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    # Left vertical: A -> C
    c.rect(142, h - 208, 1, 52, stroke=0, fill=1)
    p = c.beginPath()
    p.moveTo(139, h - 204)
    p.lineTo(142.5, h - 208)
    p.lineTo(146, h - 204)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    # Right vertical: B -> D
    c.rect(232, h - 208, 1, 52, stroke=0, fill=1)
    p = c.beginPath()
    p.moveTo(229, h - 204)
    p.lineTo(232.5, h - 208)
    p.lineTo(236, h - 204)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    c.setFont("Times-Roman", 12)
    c.drawCentredString(w / 2, h - 802, "2")
    c.showPage()
    c.save()
    return pdf_path
