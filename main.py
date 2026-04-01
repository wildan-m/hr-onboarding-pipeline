#!/usr/bin/env python3
"""
HR Onboarding Document Pipeline — CLI Entry Point

Accepts an employee data file (JSON) and generates a complete onboarding
document package containing all forms required by company policy and
federal regulations.

Usage:
    python main.py employee.json
    python main.py employee.json --output-dir ./packets --zip
    python main.py --help
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from pydantic import ValidationError

from generator import generate_documents
from schema import Employee


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="onboarding-pipeline",
        description=(
            "Generate a complete HR onboarding document package for a new hire. "
            "Reads structured employee data from a JSON file, determines required "
            "documents based on employment type and company rules, fills each form, "
            "and produces a single merged PDF or zip archive."
        ),
    )
    parser.add_argument(
        "employee_file",
        type=Path,
        help="Path to employee data JSON file",
    )
    parser.add_argument(
        "-o", "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for generated documents (default: ./output)",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        dest="use_zip",
        help="Output individual PDFs in a zip archive instead of a merged PDF",
    )
    parser.add_argument(
        "--rules",
        type=Path,
        default=None,
        help="Path to custom rules config JSON (default: built-in rules_config.json)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    return parser.parse_args(argv)


def load_employee(path: Path) -> Employee:
    """Load and validate employee data from a JSON file."""
    if not path.exists():
        print(f"Error: File not found: {path}", file=sys.stderr)
        sys.exit(1)

    try:
        with open(path) as f:
            raw = json.load(f)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in {path}: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        return Employee(**raw)
    except ValidationError as e:
        print(f"Error: Employee data validation failed:\n{e}", file=sys.stderr)
        sys.exit(1)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    setup_logging(args.verbose)

    logger = logging.getLogger("onboarding-pipeline")

    # Load and validate
    logger.info("Loading employee data from %s", args.employee_file)
    employee = load_employee(args.employee_file)
    logger.info("Employee: %s (%s)", employee.full_name, employee.employment_type.value)

    # Generate
    try:
        output_path = generate_documents(
            employee=employee,
            output_dir=args.output_dir,
            merge=not args.use_zip,
            rules_path=args.rules,
        )
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"\nOnboarding packet generated: {output_path}")
    print(f"Manifest: {args.output_dir / f'manifest_{employee.last_name.lower()}.txt'}")


if __name__ == "__main__":
    main()
