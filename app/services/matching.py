import json
import logging
from datetime import datetime, timezone

import httpx

from app.config import settings
from app.models.envelope import AuditEntry, Decision, ExecutionEnvelope, MatchingResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Reference dataset — 10 commodity categories with HS codes
# ---------------------------------------------------------------------------
REFERENCE_DATASET: list[dict] = [
    {
        "hs_code": "8471.30.0100",
        "description": "laptops, notebook computers, portable computers",
        "category": "electronics",
        "restricted": False,
        "typical_weight_kg": 2.0,
    },
    {
        "hs_code": "8517.12.0000",
        "description": "smartphones, mobile phones, cellular handsets",
        "category": "electronics",
        "restricted": False,
        "typical_weight_kg": 0.2,
    },
    {
        "hs_code": "6110.20.2075",
        "description": "cotton knitted sweaters, jerseys, pullovers, sweatshirts",
        "category": "apparel",
        "restricted": False,
        "typical_weight_kg": 0.5,
    },
    {
        "hs_code": "8703.23.0000",
        "description": "passenger motor vehicles, cars, automobiles",
        "category": "vehicles",
        "restricted": True,
        "typical_weight_kg": 1500.0,
    },
    {
        "hs_code": "0901.11.0000",
        "description": "coffee beans, green coffee, unroasted coffee",
        "category": "food_beverages",
        "restricted": False,
        "typical_weight_kg": 10.0,
    },
    {
        "hs_code": "3004.90.9230",
        "description": "pharmaceutical products, medicines, drugs, medicaments",
        "category": "pharmaceuticals",
        "restricted": True,
        "typical_weight_kg": 0.3,
    },
    {
        "hs_code": "9403.20.0078",
        "description": "metal furniture, office furniture, steel desks and chairs",
        "category": "furniture",
        "restricted": False,
        "typical_weight_kg": 25.0,
    },
    {
        "hs_code": "8525.80.3010",
        "description": "digital cameras, video cameras, webcams, imaging devices",
        "category": "electronics",
        "restricted": False,
        "typical_weight_kg": 0.5,
    },
    {
        "hs_code": "6403.99.9065",
        "description": "leather shoes, footwear with leather uppers",
        "category": "footwear",
        "restricted": False,
        "typical_weight_kg": 0.8,
    },
    {
        "hs_code": "8443.32.1000",
        "description": "printers, inkjet printers, laser printers, printing machines",
        "category": "electronics",
        "restricted": False,
        "typical_weight_kg": 5.0,
    },
]

SYSTEM_PROMPT = (
    "You are a customs HS code classification expert. "
    "Given a commodity description and a reference dataset of HS codes, "
    "identify the single best matching entry.\n\n"
    "Respond ONLY with valid JSON — no markdown fences, no extra text:\n"
    '{"matched_code": "XXXX.XX.XXXX", "match_confidence": 0.0, "rationale": "..."}\n\n'
    "Rules:\n"
    "- matched_code MUST come from the provided reference dataset.\n"
    "- match_confidence must be a float between 0.0 and 1.0.\n"
    "- If no entry is a reasonable match, set match_confidence below 0.50."
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_messages(description: str) -> list[dict]:
    user_content = (
        f"Commodity Description: {description}\n\n"
        f"Reference Dataset:\n{json.dumps(REFERENCE_DATASET, indent=2)}\n\n"
        "Return the best matching HS code as JSON."
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


async def _call_openai(description: str) -> dict:
    """
    Call OpenAI Chat Completions API using httpx.AsyncClient.
    Returns parsed JSON dict from LLM response.
    Raises on timeout (>10 s) or HTTP error.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.openai_model,
                "messages": _build_messages(description),
                "response_format": {"type": "json_object"},
                "temperature": 0.0,
            },
        )
        response.raise_for_status()
        payload = response.json()
        raw_content = payload["choices"][0]["message"]["content"]
        return json.loads(raw_content)


def _parse_llm_result(llm_data: dict) -> MatchingResult:
    """Convert raw LLM JSON into a validated MatchingResult."""
    matched_code = str(llm_data["matched_code"])
    match_confidence = float(llm_data["match_confidence"])
    rationale = str(llm_data.get("rationale", ""))

    # Verify matched_code is from our reference dataset
    valid_codes = {item["hs_code"] for item in REFERENCE_DATASET}
    if matched_code not in valid_codes:
        raise ValueError(f"LLM returned unknown HS code: {matched_code}")

    return MatchingResult(
        matched_code=matched_code,
        match_confidence=match_confidence,
        rationale=rationale,
        fallback_used=True,
        source="llm_match",
    )


async def match_commodity(envelope: ExecutionEnvelope) -> ExecutionEnvelope:
    """
    Attempt LLM-based HS code matching using the commodity description.
    Updates matching_results, decision, and audit on the envelope.
    Never raises — on any failure returns a no_match result and routes to hitl_review.
    """
    envelope_id = envelope.envelope_id or "unknown"
    threshold = envelope.processing_instructions.confidence_threshold
    ext = envelope.extraction

    description: str = (
        ext.commodity_desc.value
        if ext.commodity_desc is not None
        else (ext.commodity_code.value if ext.commodity_code is not None else "")
    )

    matching_result: MatchingResult
    audit_result: str
    audit_details: dict

    try:
        llm_data = await _call_openai(str(description))
        matching_result = _parse_llm_result(llm_data)
        audit_result = "matched"
        audit_details = {
            "envelope_id": envelope_id,
            "matched_code": matching_result.matched_code,
            "match_confidence": matching_result.match_confidence,
        }
    except (httpx.TimeoutException, httpx.HTTPError) as exc:
        logger.warning("LLM HTTP error for envelope %s: %s", envelope_id, exc)
        matching_result = MatchingResult(fallback_used=False, source="no_match")
        audit_result = "llm_error"
        audit_details = {"envelope_id": envelope_id, "error": str(exc)}
    except (KeyError, ValueError, json.JSONDecodeError, TypeError) as exc:
        logger.warning("LLM parse error for envelope %s: %s", envelope_id, exc)
        matching_result = MatchingResult(fallback_used=False, source="no_match")
        audit_result = "parse_error"
        audit_details = {"envelope_id": envelope_id, "error": str(exc)}

    # Override decision if match confidence is too low or matching failed
    current_route = envelope.decision.route if envelope.decision else "hitl_review"
    if (
        matching_result.source == "no_match"
        or (matching_result.match_confidence is not None and matching_result.match_confidence < 0.70)
    ):
        current_route = "hitl_review"

    envelope.matching_results = matching_result
    envelope.decision = Decision(route=current_route)
    envelope.audit.append(
        AuditEntry(
            timestamp=utc_now_iso(),
            service="matching_service",
            action="match",
            result=audit_result,
            details=audit_details,
        )
    )
    return envelope


def needs_matching(envelope: ExecutionEnvelope) -> bool:
    """True when commodity_code is absent or its confidence is below threshold."""
    ext = envelope.extraction
    threshold = envelope.processing_instructions.confidence_threshold
    if ext.commodity_code is None:
        return True
    return ext.commodity_code.confidence < threshold
