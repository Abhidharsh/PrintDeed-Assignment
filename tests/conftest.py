import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def make_envelope(
    *,
    shipment_confidence: float = 0.95,
    recipient_confidence: float = 0.93,
    commodity_code_confidence: float = 0.92,
    commodity_desc_confidence: float = 0.91,
    ship_date: str = "2025-10-15",
    ship_date_confidence: float = 0.94,
    hitl_on_failure: bool = True,
    threshold: float = 0.80,
    envelope_id: str = "env-test-001",
) -> dict:
    return {
        "envelope_id": envelope_id,
        "extraction": {
            "shipment_id": {"value": "SHP-001", "confidence": shipment_confidence},
            "ship_date": {"value": ship_date, "confidence": ship_date_confidence},
            "recipient_name": {"value": "Jane Doe", "confidence": recipient_confidence},
            "commodity_code": {"value": "8471.30.0100", "confidence": commodity_code_confidence},
            "commodity_desc": {"value": "laptop computer", "confidence": commodity_desc_confidence},
        },
        "processing_instructions": {
            "confidence_threshold": threshold,
            "hitl_on_failure": hitl_on_failure,
        },
    }
