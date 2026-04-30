from fastapi import APIRouter, HTTPException

from app.exceptions import SchemaValidationError
from app.models.envelope import ExecutionEnvelope
from app.services.matching import match_commodity
from app.services.validation import validate_envelope

router = APIRouter(tags=["matching"])


@router.post("/match", response_model=ExecutionEnvelope)
async def match(envelope: ExecutionEnvelope):
    try:
        envelope = validate_envelope(envelope)
    except SchemaValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": "Schema validation failed", "errors": exc.errors},
        )
    return await match_commodity(envelope)
