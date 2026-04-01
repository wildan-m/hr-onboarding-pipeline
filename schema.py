"""
Pydantic models for employee onboarding data.

Defines the canonical shape of employee records consumed by the rules engine
and document generator. Validation happens here so downstream code can assume
clean data.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class EmploymentType(str, Enum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACTOR = "contractor"
    INTERN = "intern"


class FilingStatus(str, Enum):
    SINGLE = "single"
    MARRIED_FILING_JOINTLY = "married_filing_jointly"
    MARRIED_FILING_SEPARATELY = "married_filing_separately"
    HEAD_OF_HOUSEHOLD = "head_of_household"


class Address(BaseModel):
    street: str = Field(..., min_length=1)
    city: str = Field(..., min_length=1)
    state: str = Field(..., min_length=2, max_length=2, description="Two-letter state code")
    zip_code: str = Field(..., pattern=r"^\d{5}(-\d{4})?$")

    @field_validator("state")
    @classmethod
    def uppercase_state(cls, v: str) -> str:
        return v.upper()

    @property
    def full(self) -> str:
        return f"{self.street}, {self.city}, {self.state} {self.zip_code}"


class EmergencyContact(BaseModel):
    name: str = Field(..., min_length=1)
    relationship: str = Field(..., min_length=1)
    phone: str = Field(..., min_length=10)


class BankInfo(BaseModel):
    """Direct deposit details, required for employees (not contractors)."""
    routing_number: str = Field(..., pattern=r"^\d{9}$")
    account_number: str = Field(..., min_length=4)
    account_type: str = Field(..., pattern=r"^(checking|savings)$")


class Employee(BaseModel):
    """
    Root model representing a new hire entering the onboarding pipeline.
    All fields use strict validation so the rules engine and PDF filler
    never encounter malformed data.
    """

    # Identity
    first_name: str = Field(..., min_length=1)
    last_name: str = Field(..., min_length=1)
    middle_initial: Optional[str] = Field(None, max_length=1)
    ssn_last4: str = Field(..., pattern=r"^\d{4}$", description="Last four digits of SSN")
    date_of_birth: date
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(..., min_length=10)

    # Address
    address: Address

    # Employment
    employment_type: EmploymentType
    department: str = Field(..., min_length=1)
    job_title: str = Field(..., min_length=1)
    start_date: date
    salary: float = Field(..., gt=0)
    manager_name: str = Field(..., min_length=1)

    # Tax (relevant for W-4)
    filing_status: Optional[FilingStatus] = None
    withholding_allowances: int = Field(default=0, ge=0)

    # Emergency contact
    emergency_contact: EmergencyContact

    # Banking (optional — contractors often invoice separately)
    bank_info: Optional[BankInfo] = None

    # Contractor-specific
    business_name: Optional[str] = None
    ein: Optional[str] = Field(None, pattern=r"^\d{2}-\d{7}$", description="Employer Identification Number")

    @property
    def full_name(self) -> str:
        parts = [self.first_name]
        if self.middle_initial:
            parts.append(f"{self.middle_initial}.")
        parts.append(self.last_name)
        return " ".join(parts)

    @field_validator("middle_initial")
    @classmethod
    def uppercase_middle_initial(cls, v: Optional[str]) -> Optional[str]:
        return v.upper() if v else v
