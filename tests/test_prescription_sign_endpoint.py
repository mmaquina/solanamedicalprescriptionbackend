import pytest
from fastapi import HTTPException

from src.routers.prescriptions import sign_prescription


@pytest.mark.asyncio
async def test_sign_prescription_rejects_legacy_signature_param():
    """
    The sign endpoint no longer accepts a client-provided ?signature=... query parameter.
    Ensure it raises a 400 with a structured, helpful error payload.
    """
    with pytest.raises(HTTPException) as excinfo:
        # Directly call the route function to unit-test the early validation logic.
        # We pass a dummy user object; it won't be used because the error triggers before DB access.
        await sign_prescription(
            prescription_id="rx_123",
            signature="abc123",
            user={"_id": "user_1", "role": "doctor"},
        )

    err = excinfo.value
    assert err.status_code == 400
    assert isinstance(err.detail, dict)
    assert err.detail.get("code") == "DEPRECATED_SIGNATURE_PARAM"
    assert "how_to_use_now" in err.detail
    assert "migration_notes" in err.detail
