"""
Test suite — covers the 5 required cases plus additional edge cases.

Required cases:
  TC-1  All valid → auto_approve
  TC-2  Low confidence → hitl_review
  TC-3  Low commodity_code.confidence → LLM matching triggered
  TC-4  Invalid input (missing required fields) → HTTP 422
  TC-5  LLM failure → graceful fallback, route = hitl_review

Extra cases:
  TC-6  hitl_on_failure=False + failure → rejected
  TC-7  ship_date in the future → fails date validation
  TC-8  Health endpoint returns 200 with expected payload
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from tests.conftest import make_envelope

# ---------------------------------------------------------------------------
# TC-1: All fields valid → auto_approve
# ---------------------------------------------------------------------------

def test_valid_envelope_auto_approve(client):
    payload = make_envelope()
    resp = client.post("/validate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["decision"]["route"] == "auto_approve"
    assert data["validation_results"] is not None
    assert all(r["status"] == "passed" for r in data["validation_results"])
    assert len(data["audit"]) == 1
    assert data["audit"][0]["service"] == "validation_service"
    assert data["audit"][0]["result"] == "passed"


# ---------------------------------------------------------------------------
# TC-2: Low confidence field → hitl_review
# ---------------------------------------------------------------------------

def test_low_confidence_hitl_review(client):
    payload = make_envelope(recipient_confidence=0.55)  # below default 0.80
    resp = client.post("/validate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["decision"]["route"] == "hitl_review"
    failed = [r for r in data["validation_results"] if r["status"] == "failed"]
    assert any(r["field"] == "recipient_name" for r in failed)


# ---------------------------------------------------------------------------
# TC-3: Low commodity_code confidence → LLM matching triggered in /process
# ---------------------------------------------------------------------------

def _mock_openai_success():
    """Build a mock httpx response simulating a successful OpenAI response."""
    llm_content = json.dumps(
        {
            "matched_code": "8471.30.0100",
            "match_confidence": 0.88,
            "rationale": "Description mentions laptop which maps to portable computers HS code.",
        }
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": llm_content}}]
    }
    return mock_resp


def test_low_commodity_code_triggers_llm(client):
    payload = make_envelope(commodity_code_confidence=0.45)  # below threshold

    mock_resp = _mock_openai_success()

    with patch("app.services.matching.httpx.AsyncClient") as mock_class:
        mock_instance = AsyncMock()
        mock_instance.post = AsyncMock(return_value=mock_resp)
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        resp = client.post("/process", json=payload)

    assert resp.status_code == 200
    data = resp.json()
    assert data["matching_results"] is not None
    assert data["matching_results"]["source"] == "llm_match"
    assert data["matching_results"]["fallback_used"] is True
    assert data["matching_results"]["matched_code"] == "8471.30.0100"
    assert data["matching_results"]["match_confidence"] == 0.88
    # Audit should contain both validation and matching entries
    services = [a["service"] for a in data["audit"]]
    assert "validation_service" in services
    assert "matching_service" in services


# ---------------------------------------------------------------------------
# TC-4: Missing required fields → HTTP 422
# ---------------------------------------------------------------------------

def test_invalid_input_missing_fields_returns_422(client):
    payload = {
        # shipment_id and recipient_name are absent; commodity_* also absent
        "extraction": {
            "ship_date": {"value": "2025-10-15", "confidence": 0.95},
        },
        "processing_instructions": {"confidence_threshold": 0.80, "hitl_on_failure": True},
    }
    resp = client.post("/validate", json=payload)
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert "errors" in detail
    fields_reported = [e["field"] for e in detail["errors"]]
    assert "shipment_id" in fields_reported
    assert "recipient_name" in fields_reported


# ---------------------------------------------------------------------------
# TC-5: LLM timeout → graceful fallback, route forced to hitl_review
# ---------------------------------------------------------------------------

def test_llm_timeout_graceful_fallback(client):
    payload = make_envelope(commodity_code_confidence=0.45)

    with patch("app.services.matching.httpx.AsyncClient") as mock_class:
        mock_instance = AsyncMock()
        mock_instance.post = AsyncMock(
            side_effect=httpx.TimeoutException("Read timed out")
        )
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        resp = client.post("/match", json=payload)

    assert resp.status_code == 200
    data = resp.json()
    assert data["matching_results"]["source"] == "no_match"
    assert data["matching_results"]["fallback_used"] is False
    assert data["decision"]["route"] == "hitl_review"
    audit_results = [a["result"] for a in data["audit"] if a["service"] == "matching_service"]
    assert "llm_error" in audit_results


# ---------------------------------------------------------------------------
# TC-6: hitl_on_failure=False + confidence failure → rejected
# ---------------------------------------------------------------------------

def test_low_confidence_no_hitl_rejected(client):
    payload = make_envelope(recipient_confidence=0.50, hitl_on_failure=False)
    resp = client.post("/validate", json=payload)
    assert resp.status_code == 200
    assert resp.json()["decision"]["route"] == "rejected"


# ---------------------------------------------------------------------------
# TC-7: ship_date in the future → fails date validation
# ---------------------------------------------------------------------------

def test_future_ship_date_fails_validation(client):
    payload = make_envelope(ship_date="2099-01-01")
    resp = client.post("/validate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["decision"]["route"] == "hitl_review"
    date_results = [r for r in data["validation_results"] if r["field"] == "ship_date"]
    assert date_results and date_results[0]["status"] == "failed"
    assert "future" in date_results[0]["reason"].lower()


# ---------------------------------------------------------------------------
# TC-8: Health endpoint
# ---------------------------------------------------------------------------

def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "validation"
    assert data["version"] == "1.0"


# ---------------------------------------------------------------------------
# TC-9: LLM returns bad JSON → graceful parse error fallback
# ---------------------------------------------------------------------------

def test_llm_bad_json_graceful_fallback(client):
    payload = make_envelope(commodity_code_confidence=0.45)

    bad_resp = MagicMock()
    bad_resp.status_code = 200
    bad_resp.raise_for_status = MagicMock()
    bad_resp.json.return_value = {
        "choices": [{"message": {"content": "not valid json at all"}}]
    }

    with patch("app.services.matching.httpx.AsyncClient") as mock_class:
        mock_instance = AsyncMock()
        mock_instance.post = AsyncMock(return_value=bad_resp)
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        resp = client.post("/match", json=payload)

    assert resp.status_code == 200
    data = resp.json()
    assert data["matching_results"]["source"] == "no_match"
    assert data["decision"]["route"] == "hitl_review"


# ---------------------------------------------------------------------------
# TC-10: /process with high commodity_code confidence skips matching
# ---------------------------------------------------------------------------

def test_process_high_confidence_skips_llm(client):
    payload = make_envelope(commodity_code_confidence=0.95)

    with patch("app.services.matching._call_openai") as mock_llm:
        resp = client.post("/process", json=payload)

    assert resp.status_code == 200
    data = resp.json()
    # matching_results should be None — LLM was never needed
    assert data["matching_results"] is None
    mock_llm.assert_not_called()
