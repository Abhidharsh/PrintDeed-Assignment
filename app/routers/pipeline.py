from fastapi import APIRouter, HTTPException

from app.exceptions import SchemaValidationError
from app.models.envelope import ExecutionEnvelope
from app.services.matching import match_commodity, needs_matching
from app.services.validation import validate_envelope

router = APIRouter(tags=["pipeline"])


@router.post("/process", response_model=ExecutionEnvelope)
async def process(envelope: ExecutionEnvelope):
    try:
        envelope = validate_envelope(envelope)
    except SchemaValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": "Schema validation failed", "errors": exc.errors},
        )

    if needs_matching(envelope):
        envelope = await match_commodity(envelope)

    return envelope
