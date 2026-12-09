"""Typed models for the permitting ontology (see schema.yaml)."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

SCHEMA_PATH = Path(__file__).with_name("schema.yaml")


@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    """Return the parsed ontology schema."""
    return yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))


def _enum(name: str) -> type[StrEnum]:
    return StrEnum(name, {v.upper(): v for v in load_schema()["enums"][name]})


PermitType = _enum("PermitType")
PermitStatus = _enum("PermitStatus")
InspectionResult = _enum("InspectionResult")
StakeholderRole = _enum("StakeholderRole")
DocType = _enum("DocType")
Classification = _enum("Classification")


class _Obj(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tenant(_Obj):
    tenant_id: str
    name: str


class Jurisdiction(_Obj):
    jurisdiction_id: str
    name: str


class Regulation(_Obj):
    regulation_id: str
    code: str
    title: str
    jurisdiction_id: str
    applies_to: list[PermitType]
    summary: str


class Project(_Obj):
    project_id: str
    tenant_id: str
    name: str
    jurisdiction_id: str
    project_type: str


class Permit(_Obj):
    permit_id: str
    tenant_id: str
    project_id: str
    permit_type: PermitType
    status: PermitStatus
    submitted_on: date | None
    expires_on: date | None
    reviewer_id: str | None
    regulation_ids: list[str]
    required_doc_types: list[DocType]


class Inspection(_Obj):
    inspection_id: str
    tenant_id: str
    permit_id: str
    inspected_on: date
    result: InspectionResult
    notes: str


class Stakeholder(_Obj):
    stakeholder_id: str
    tenant_id: str
    name: str
    role: StakeholderRole


class Document(_Obj):
    document_id: str
    tenant_id: str
    project_id: str
    permit_ids: list[str]
    doc_type: DocType
    classification: Classification
    title: str
    body: str


class User(_Obj):
    user_id: str
    tenant_id: str
    role: str


OBJECT_MODELS: dict[str, type[_Obj]] = {
    "Tenant": Tenant,
    "Jurisdiction": Jurisdiction,
    "Regulation": Regulation,
    "Project": Project,
    "Permit": Permit,
    "Inspection": Inspection,
    "Stakeholder": Stakeholder,
    "Document": Document,
}
