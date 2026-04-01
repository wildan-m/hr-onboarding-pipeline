"""
Config-driven rules engine for determining required onboarding documents.

Rules are loaded from ``rules_config.json`` at module level. Each rule
specifies the employment types it applies to and an optional condition
evaluated against employee data. The engine returns a manifest of documents
the employee must complete, along with the reasoning for each.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from schema import Employee, EmploymentType

logger = logging.getLogger(__name__)

RULES_CONFIG_PATH = Path(__file__).parent / "rules_config.json"


@dataclass
class DocumentRequirement:
    """One required document and why the engine selected it."""
    document_type: str
    display_name: str
    mapping_file: str
    reason: str
    priority: int = 0  # lower = should appear earlier in the packet


@dataclass
class RulesResult:
    """Aggregated output of the rules engine."""
    employee_name: str
    employment_type: str
    documents: list[DocumentRequirement] = field(default_factory=list)

    @property
    def document_types(self) -> list[str]:
        return [d.document_type for d in self.documents]


def _load_rules(path: Path | None = None) -> list[dict[str, Any]]:
    """Load and return the rules list from the JSON config file."""
    config_path = path or RULES_CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(f"Rules config not found: {config_path}")
    with open(config_path) as f:
        config = json.load(f)
    return config.get("rules", [])


def _evaluate_condition(condition: dict[str, Any] | None, employee: Employee) -> bool:
    """
    Evaluate an optional condition dict against employee data.

    Supported operators:
        field_equals:   { "field": "department", "value": "Engineering" }
        field_not_null: { "field": "bank_info" }
        salary_above:   { "threshold": 50000 }
        always:         {} — unconditionally true

    Returns True when no condition is specified (the rule always applies).
    """
    if condition is None:
        return True

    op = condition.get("operator", "always")

    if op == "always":
        return True

    if op == "field_equals":
        val = getattr(employee, condition["field"], None)
        # Handle enum comparison
        if hasattr(val, "value"):
            val = val.value
        return val == condition["value"]

    if op == "field_not_null":
        return getattr(employee, condition["field"], None) is not None

    if op == "salary_above":
        return employee.salary > condition["threshold"]

    logger.warning("Unknown condition operator '%s', treating as True", op)
    return True


def evaluate(employee: Employee, rules_path: Path | None = None) -> RulesResult:
    """
    Run the rules engine against an employee record.

    Returns a ``RulesResult`` containing every document the employee must
    complete as part of their onboarding packet.
    """
    rules = _load_rules(rules_path)
    result = RulesResult(
        employee_name=employee.full_name,
        employment_type=employee.employment_type.value,
    )

    emp_type = employee.employment_type.value

    for rule in rules:
        applies_to: list[str] = rule.get("applies_to", [])

        # "all" is a wildcard — applies regardless of employment type
        if "all" not in applies_to and emp_type not in applies_to:
            continue

        condition = rule.get("condition")
        if not _evaluate_condition(condition, employee):
            logger.debug(
                "Rule '%s' condition not met for %s, skipping",
                rule["document_type"],
                employee.full_name,
            )
            continue

        reason = rule.get("reason", "Required by company policy")
        # Substitute {employment_type} in reason text for clarity
        reason = reason.replace("{employment_type}", emp_type.replace("_", " "))

        result.documents.append(
            DocumentRequirement(
                document_type=rule["document_type"],
                display_name=rule["display_name"],
                mapping_file=rule["mapping_file"],
                reason=reason,
                priority=rule.get("priority", 50),
            )
        )

    # Sort by priority so the most important documents come first
    result.documents.sort(key=lambda d: d.priority)

    logger.info(
        "Rules engine: %s (%s) requires %d document(s)",
        employee.full_name,
        emp_type,
        len(result.documents),
    )

    return result
