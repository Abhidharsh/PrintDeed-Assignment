from fastapi import APIRouter, HTTPException

from app.exceptions import SchemaValidationError
from app.models.envelope import ExecutionEnvelope
from app.services.validation import validate_envelope

router = APIRouter(tags=["validation"])


@router.get("/health")
async def health():
    return {"status": "ok", "service": "validation", "version": "1.0"}


@router.post("/validate", response_model=ExecutionEnvelope)
async def validate(envelope: ExecutionEnvelope):
    try:
        return validate_envelope(envelope)
    except SchemaValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": "Schema validation failed", "errors": exc.errors},
        )
