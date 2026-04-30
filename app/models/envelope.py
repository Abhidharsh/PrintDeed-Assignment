from typing import Any, Optional
from pydantic import BaseModel, Field


class FieldValue(BaseModel):
    value: Any
    confidence: float = Field(ge=0.0, le=1.0)


class Extraction(BaseModel):
    shipment_id: Optional[FieldValue] = None
    ship_date: Optional[FieldValue] = None
    recipient_name: Optional[FieldValue] = None
    commodity_code: Optional[FieldValue] = None
    commodity_desc: Optional[FieldValue] = None


class ProcessingInstructions(BaseModel):
    confidence_threshold: float = Field(ge=0.0, le=1.0)
    hitl_on_failure: bool = True


class ValidationFieldResult(BaseModel):
    field: str
    status: str  # "passed" | "failed"
    reason: Optional[str] = None


class MatchingResult(BaseModel):
    matched_code: Optional[str] = None
    match_confidence: Optional[float] = None
    rationale: Optional[str] = None
    fallback_used: bool
    source: str  # "llm_match" | "no_match"


class Decision(BaseModel):
    route: str  # "auto_approve" | "hitl_review" | "rejected"


class AuditEntry(BaseModel):
    timestamp: str
    service: str
    action: str
    result: str
    details: dict[str, Any] = {}


class ExecutionEnvelope(BaseModel):
    envelope_id: Optional[str] = None
    extraction: Extraction
    processing_instructions: ProcessingInstructions
    validation_results: Optional[list[ValidationFieldResult]] = None
    matching_results: Optional[MatchingResult] = None
    decision: Optional[Decision] = None
    audit: list[AuditEntry] = []
