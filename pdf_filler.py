"""
PDF template filler using coordinate-based field mappings.

Each document type has a JSON mapping file that defines where on the page
each data field should be rendered. This module overlays employee data onto
blank PDF templates using reportlab, and can also generate standalone
single-page PDFs when no template exists (useful for bootstrapping without
pre-designed forms).
"""

from __future__ import annotations

import json
import logging
from io import BytesIO
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

logger = logging.getLogger(__name__)

PAGE_WIDTH, PAGE_HEIGHT = LETTER


def load_mapping(mapping_path: str | Path) -> dict[str, Any]:
    """Load a field mapping JSON file and validate its structure."""
    path = Path(mapping_path)
    if not path.exists():
        raise FileNotFoundError(f"Mapping file not found: {path}")

    with open(path) as f:
        mapping = json.load(f)

    required_keys = {"document_type", "page_size", "fields"}
    missing = required_keys - set(mapping.keys())
    if missing:
        raise ValueError(f"Mapping file {path.name} missing required keys: {missing}")

    return mapping


def _resolve_value(field_name: str, employee_data: dict[str, Any]) -> str | None:
    """
    Resolve a dotted field name against the flat/nested employee data dict.

    Supports paths like "address.street", "emergency_contact.name", and
    simple top-level keys like "full_name".
    """
    parts = field_name.split(".")
    current: Any = employee_data
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
        if current is None:
            return None
    return str(current)


def _draw_field_labels(c: canvas.Canvas, mapping: dict[str, Any]) -> None:
    """
    Draw light-grey field labels/boxes so the generated PDF looks like
    a real form even without a template underneath. This gives context
    to the filled values.
    """
    c.setStrokeColorRGB(0.8, 0.8, 0.8)
    c.setFillColorRGB(0.6, 0.6, 0.6)
    c.setFont("Helvetica", 7)

    for field in mapping.get("fields", []):
        x = field["x"]
        y = field["y"]
        label = field.get("label", field["field_name"])
        # Draw label above the field position
        c.drawString(x, y + 12, label)
        # Draw a subtle underline where the value will go
        c.setStrokeColorRGB(0.85, 0.85, 0.85)
        c.line(x, y - 2, x + field.get("max_width", 200), y - 2)

    # Reset colors
    c.setFillColorRGB(0, 0, 0)
    c.setStrokeColorRGB(0, 0, 0)


def fill_pdf(
    mapping_path: str | Path,
    employee_data: dict[str, Any],
    template_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> bytes:
    """
    Generate a filled PDF by overlaying employee data at mapped coordinates.

    Args:
        mapping_path: Path to the JSON field mapping file.
        employee_data: Flat/nested dict of employee data (typically from
                       ``Employee.model_dump()`` with computed fields added).
        template_path: Optional path to a blank PDF template. When provided,
                       data is overlaid on top of the existing template pages.
                       When omitted, a standalone form is generated.
        output_path: Optional path to write the output PDF. When omitted,
                     the PDF bytes are returned without writing to disk.

    Returns:
        The filled PDF as bytes.
    """
    mapping = load_mapping(mapping_path)
    document_type = mapping["document_type"]
    display_name = mapping.get("display_name", document_type)

    logger.info("Filling document: %s", display_name)

    if template_path and Path(template_path).exists():
        return _fill_with_template(mapping, employee_data, template_path, output_path)
    else:
        return _fill_standalone(mapping, employee_data, output_path)


def _fill_standalone(
    mapping: dict[str, Any],
    employee_data: dict[str, Any],
    output_path: str | Path | None,
) -> bytes:
    """Generate a form PDF from scratch when no template is available."""
    buf = BytesIO()
    page_w, page_h = mapping["page_size"]
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))

    # Document header
    display_name = mapping.get("display_name", mapping["document_type"])
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(page_w / 2, page_h - 40, display_name)

    # Subtitle with company name
    c.setFont("Helvetica", 10)
    c.drawCentredString(page_w / 2, page_h - 58, "Acme Corporation  |  Human Resources Department")

    # Separator line
    c.setStrokeColorRGB(0.3, 0.3, 0.3)
    c.line(40, page_h - 68, page_w - 40, page_h - 68)
    c.setStrokeColorRGB(0, 0, 0)

    # Draw field labels for context
    _draw_field_labels(c, mapping)

    # Fill in the actual values
    skipped = []
    for field in mapping.get("fields", []):
        field_name = field["field_name"]
        x = field["x"]
        y = field["y"]
        font_size = field.get("font_size", 11)
        font_name = field.get("font", "Helvetica")
        max_width = field.get("max_width", 250)

        value = _resolve_value(field_name, employee_data)
        if value is None:
            skipped.append(field_name)
            continue

        c.setFont(font_name, font_size)

        # Truncate if the rendered text would exceed max_width
        while c.stringWidth(value, font_name, font_size) > max_width and len(value) > 1:
            value = value[:-1]

        c.drawString(x, y, value)

    if skipped:
        logger.debug("Skipped %d field(s) with no data: %s", len(skipped), skipped)

    # Footer
    c.setFont("Helvetica-Oblique", 8)
    c.drawCentredString(page_w / 2, 30, "This document was generated electronically. Signature required where indicated.")

    c.save()
    pdf_bytes = buf.getvalue()

    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_bytes(pdf_bytes)
        logger.info("Wrote filled PDF to %s", output_path)

    return pdf_bytes


def _fill_with_template(
    mapping: dict[str, Any],
    employee_data: dict[str, Any],
    template_path: str | Path,
    output_path: str | Path | None,
) -> bytes:
    """
    Overlay data onto an existing PDF template.

    Uses PyPDF2 to read the template and merge a reportlab overlay
    containing the filled field values.
    """
    from PyPDF2 import PdfReader, PdfWriter

    template_reader = PdfReader(str(template_path))
    writer = PdfWriter()

    # Build the overlay as a single-page PDF in memory
    overlay_buf = BytesIO()
    page_w, page_h = mapping["page_size"]
    c = canvas.Canvas(overlay_buf, pagesize=(page_w, page_h))

    for field in mapping.get("fields", []):
        field_name = field["field_name"]
        x = field["x"]
        y = field["y"]
        font_size = field.get("font_size", 11)
        font_name = field.get("font", "Helvetica")

        value = _resolve_value(field_name, employee_data)
        if value is None:
            continue

        c.setFont(font_name, font_size)
        c.drawString(x, y, value)

    c.save()
    overlay_buf.seek(0)

    overlay_reader = PdfReader(overlay_buf)
    overlay_page = overlay_reader.pages[0]

    # Merge overlay onto each page of the template (usually page 1)
    for i, page in enumerate(template_reader.pages):
        if i == 0:
            page.merge_page(overlay_page)
        writer.add_page(page)

    out_buf = BytesIO()
    writer.write(out_buf)
    pdf_bytes = out_buf.getvalue()

    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_bytes(pdf_bytes)
        logger.info("Wrote filled PDF (with template) to %s", output_path)

    return pdf_bytes
