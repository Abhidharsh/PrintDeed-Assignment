from datetime import datetime, timezone, timedelta
from typing import Any, Optional

from app.exceptions import SchemaValidationError
from app.models.envelope import (
    AuditEntry,
    Decision,
    ExecutionEnvelope,
    ValidationFieldResult,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_schema(envelope: ExecutionEnvelope) -> list[dict]:
    """Return a list of schema error dicts; empty list means valid."""
    errors: list[dict] = []
    ext = envelope.extraction

    if ext.shipment_id is None:
        errors.append({"field": "shipment_id", "reason": "required field missing"})

    if ext.recipient_name is None:
        errors.append({"field": "recipient_name", "reason": "required field missing"})

    if ext.commodity_code is None and ext.commodity_desc is None:
        errors.append(
            {
                "field": "commodity_code / commodity_desc",
                "reason": "at least one of commodity_code or commodity_desc is required",
            }
        )

    return errors


def validate_ship_date(value: Any) -> Optional[str]:
    """Return an error string if ship_date fails business rules, else None."""
    try:
        dt = datetime.fromisoformat(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        if dt > now:
            return "ship_date is in the future"
        if (now - dt) > timedelta(days=365):
            return "ship_date is older than 365 days"
    except (ValueError, TypeError):
        return f"ship_date value '{value}' is not a valid ISO date"
    return None


def validate_envelope(envelope: ExecutionEnvelope) -> ExecutionEnvelope:
    """
    Run schema check, confidence check, date validation, and decision routing.
    Raises SchemaValidationError if required fields are absent.
    Mutates and returns the envelope with validation_results, decision, and audit updated.
    """
    schema_errors = check_schema(envelope)
    if schema_errors:
        raise SchemaValidationError(schema_errors)

    threshold = envelope.processing_instructions.confidence_threshold
    hitl = envelope.processing_instructions.hitl_on_failure
    ext = envelope.extraction
    envelope_id = envelope.envelope_id or "unknown"

    field_results: dict[str, ValidationFieldResult] = {}
    failed_fields: list[str] = []

    # Confidence checks for all present fields
    for fname in ("shipment_id", "ship_date", "recipient_name", "commodity_code", "commodity_desc"):
        fval = getattr(ext, fname)
        if fval is None:
            continue
        if fval.confidence < threshold:
            field_results[fname] = ValidationFieldResult(
                field=fname,
                status="failed",
                reason=f"confidence {fval.confidence:.2f} below threshold {threshold:.2f}",
            )
            failed_fields.append(fname)
        else:
            field_results[fname] = ValidationFieldResult(field=fname, status="passed")

    # Date business rule for ship_date (applied regardless of confidence result)
    if ext.ship_date is not None:
        date_error = validate_ship_date(ext.ship_date.value)
        if date_error:
            if "ship_date" in field_results:
                existing = field_results["ship_date"]
                existing.status = "failed"
                prior = f"{existing.reason}; " if existing.reason else ""
                existing.reason = f"{prior}{date_error}"
            else:
                field_results["ship_date"] = ValidationFieldResult(
                    field="ship_date", status="failed", reason=date_error
                )
            if "ship_date" not in failed_fields:
                failed_fields.append("ship_date")

    has_failure = len(failed_fields) > 0

    # Decision routing
    if not has_failure:
        route = "auto_approve"
    elif hitl:
        route = "hitl_review"
    else:
        route = "rejected"

    audit_entry = AuditEntry(
        timestamp=utc_now_iso(),
        service="validation_service",
        action="validate",
        result="failed" if has_failure else "passed",
        details={
            "envelope_id": envelope_id,
            "threshold": threshold,
            "failed_fields": failed_fields,
            "route": route,
        },
    )

    envelope.validation_results = list(field_results.values())
    envelope.decision = Decision(route=route)
    envelope.audit.append(audit_entry)
    return envelope
