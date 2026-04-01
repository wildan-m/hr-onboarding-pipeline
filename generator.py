"""
Onboarding document pipeline orchestrator.

Coordinates the end-to-end flow:
    1. Validate employee input against the Pydantic schema
    2. Run the rules engine to determine required documents
    3. Fill each required PDF using the appropriate field mapping
    4. Package all documents into a merged PDF or a zip archive
"""

from __future__ import annotations

import logging
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

from PyPDF2 import PdfReader, PdfWriter

from pdf_filler import fill_pdf
from rules import DocumentRequirement, RulesResult, evaluate
from schema import Employee

logger = logging.getLogger(__name__)

# Static values injected into every document (company-level data)
COMPANY_DEFAULTS: dict[str, str] = {
    "employer_name": "Acme Corporation",
    "employer_ein": "12-3456789",
    "employer_address": "100 Innovation Drive, San Francisco, CA 94105",
}


def _prepare_employee_data(employee: Employee) -> dict[str, Any]:
    """
    Convert a validated Employee model into a flat-ish dict suitable for
    the PDF filler. Adds computed fields (full_name, effective_date) and
    company-level defaults.
    """
    data = employee.model_dump(mode="json")

    # Computed / convenience fields
    data["full_name"] = employee.full_name
    data["effective_date"] = str(date.today())

    # Nested convenience: address.full
    data.setdefault("address", {})["full"] = employee.address.full

    # Stringify dates for display
    data["start_date"] = employee.start_date.isoformat()
    data["date_of_birth"] = employee.date_of_birth.isoformat()

    # Format salary as currency
    data["salary"] = f"${employee.salary:,.2f}"

    # Humanize employment type
    data["employment_type"] = employee.employment_type.value.replace("_", " ").title()

    # Filing status (humanize if present)
    if employee.filing_status:
        data["filing_status"] = employee.filing_status.value.replace("_", " ").title()

    # Inject company-level fields
    data.update(COMPANY_DEFAULTS)

    return data


def _resolve_mapping_path(mapping_file: str) -> Path:
    """Resolve a mapping file path relative to the project root."""
    project_root = Path(__file__).parent
    path = project_root / mapping_file
    if not path.exists():
        raise FileNotFoundError(
            f"Mapping file '{mapping_file}' not found at {path}. "
            f"Check rules_config.json for typos."
        )
    return path


def generate_documents(
    employee: Employee,
    output_dir: Path,
    merge: bool = True,
    rules_path: Path | None = None,
) -> Path:
    """
    Run the full pipeline and write output to ``output_dir``.

    Args:
        employee: Validated employee record.
        output_dir: Directory where output files will be written.
        merge: If True, produce a single merged PDF. If False, produce
               a zip archive of individual PDFs.
        rules_path: Optional override for the rules config file.

    Returns:
        Path to the generated output file (merged PDF or zip).
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Run rules engine
    rules_result: RulesResult = evaluate(employee, rules_path)

    if not rules_result.documents:
        raise RuntimeError(
            f"Rules engine returned zero documents for {employee.full_name} "
            f"(type={employee.employment_type.value}). Check rules_config.json."
        )

    logger.info(
        "Generating %d document(s) for %s: %s",
        len(rules_result.documents),
        employee.full_name,
        ", ".join(rules_result.document_types),
    )

    # Step 2: Prepare data dict
    employee_data = _prepare_employee_data(employee)

    # Step 3: Fill each document
    filled_pdfs: list[tuple[str, bytes]] = []
    for doc in rules_result.documents:
        mapping_path = _resolve_mapping_path(doc.mapping_file)

        # Check for a template PDF in templates/ directory
        template_path = Path(__file__).parent / "templates" / f"{doc.document_type}.pdf"
        if not template_path.exists():
            template_path = None

        pdf_bytes = fill_pdf(
            mapping_path=mapping_path,
            employee_data=employee_data,
            template_path=template_path,
        )
        filename = f"{doc.document_type}_{employee.last_name.lower()}.pdf"
        filled_pdfs.append((filename, pdf_bytes))
        logger.info("  Filled: %s (%s)", doc.display_name, filename)

    # Step 4: Package output
    safe_name = employee.last_name.lower().replace(" ", "_")

    if merge:
        output_path = output_dir / f"onboarding_packet_{safe_name}.pdf"
        _merge_pdfs(filled_pdfs, output_path)
        logger.info("Merged packet written to %s", output_path)
    else:
        output_path = output_dir / f"onboarding_packet_{safe_name}.zip"
        _zip_pdfs(filled_pdfs, output_path)
        logger.info("Zip archive written to %s", output_path)

    # Write a manifest alongside the output
    manifest_path = output_dir / f"manifest_{safe_name}.txt"
    _write_manifest(rules_result, manifest_path)

    return output_path


def _merge_pdfs(pdfs: list[tuple[str, bytes]], output_path: Path) -> None:
    """Merge multiple PDF byte strings into a single PDF file."""
    writer = PdfWriter()

    for filename, pdf_bytes in pdfs:
        reader = PdfReader(BytesIO(pdf_bytes))
        for page in reader.pages:
            writer.add_page(page)

    with open(output_path, "wb") as f:
        writer.write(f)


def _zip_pdfs(pdfs: list[tuple[str, bytes]], output_path: Path) -> None:
    """Package multiple PDFs into a zip archive."""
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename, pdf_bytes in pdfs:
            zf.writestr(filename, pdf_bytes)


def _write_manifest(result: RulesResult, path: Path) -> None:
    """Write a human-readable manifest listing all generated documents."""
    lines = [
        f"Onboarding Document Manifest",
        f"============================",
        f"Employee:        {result.employee_name}",
        f"Employment Type:  {result.employment_type.replace('_', ' ').title()}",
        f"Documents:        {len(result.documents)}",
        f"",
    ]
    for i, doc in enumerate(result.documents, 1):
        lines.append(f"  {i}. {doc.display_name}")
        lines.append(f"     Reason: {doc.reason}")
        lines.append("")

    path.write_text("\n".join(lines))
    logger.debug("Manifest written to %s", path)
