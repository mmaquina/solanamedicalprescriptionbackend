from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from src.core.security import ROLE_DOCTOR, ROLE_PHARMACIST, role_required
from src.db.mongo import get_db
from src.schemas.prescription import (
    PrescriptionCreate,
    PrescriptionPublic,
    PrescriptionUpdate,
)
from src.services.notifications_service import NotificationsService
from src.services.prescription_hash import compute_prescription_hash
from src.services.solana_service import SolanaService
from src.utils.ids import new_id

router = APIRouter()


def _prescription_to_public(doc: Dict[str, Any]) -> PrescriptionPublic:
    return PrescriptionPublic(
        id=doc["_id"],
        doctor_id=doc["doctor_id"],
        patient_name=doc["patient_name"],
        patient_dob=doc["patient_dob"],
        medications=doc["medications"],
        notes=doc.get("notes"),
        status=doc["status"],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
        signature=doc.get("signature"),
        verified_by=doc.get("verified_by"),
        verified_at=doc.get("verified_at"),
    )


@router.post(
    "",
    response_model=PrescriptionPublic,
    status_code=201,
    summary="Create prescription (doctor only)",
    operation_id="create_prescription",
)
async def create_prescription(
    payload: PrescriptionCreate, user=Depends(role_required(ROLE_DOCTOR))
):
    """
    Create a new prescription.

    Permissions:
        Doctor only (creator is set to current user).
    """
    db = get_db()
    doc_id = new_id()
    now = datetime.now(timezone.utc)
    doc = {
        "_id": doc_id,
        "doctor_id": user["_id"],
        "patient_name": payload.patient_name,
        "patient_dob": payload.patient_dob,
        "medications": [m.model_dump() for m in payload.medications],
        "notes": payload.notes,
        "status": "created",
        "signature": None,
        "verified_by": None,
        "verified_at": None,
        "created_at": now,
        "updated_at": now,
    }
    await db["prescriptions"].insert_one(doc)
    # notify self
    await NotificationsService().notify_user(
        user_id=user["_id"], event="prescription_created", payload={"id": doc_id}
    )
    return _prescription_to_public(doc)


@router.get(
    "",
    response_model=List[PrescriptionPublic],
    summary="List prescriptions",
    operation_id="list_prescriptions",
)
async def list_prescriptions(
    status_filter: Optional[str] = Query(None, description="Filter by status"),
    user=Depends(role_required(ROLE_DOCTOR, ROLE_PHARMACIST)),
):
    """
    List prescriptions.

    Permissions:
        - Doctor: lists own prescriptions (optionally filtered by status)
        - Pharmacist: lists all prescriptions (optionally filtered by status)
    """
    db = get_db()
    q: Dict[str, Any] = {}
    if status_filter:
        q["status"] = status_filter

    if user["role"] == ROLE_DOCTOR:
        q["doctor_id"] = user["_id"]

    cursor = db["prescriptions"].find(q).sort("created_at", -1)
    items = [_prescription_to_public(doc) async for doc in cursor]
    return items


@router.get(
    "/{prescription_id}",
    response_model=PrescriptionPublic,
    summary="Get prescription",
    operation_id="get_prescription",
)
async def get_prescription(
    prescription_id: str = Path(..., description="Prescription ID"),
    user=Depends(role_required(ROLE_DOCTOR, ROLE_PHARMACIST)),
):
    """
    Get a prescription by ID.

    Permissions:
        - Doctor: must own the prescription
        - Pharmacist: allowed to view all
    """
    db = get_db()
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    if user["role"] == ROLE_DOCTOR and doc["doctor_id"] != user["_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    return _prescription_to_public(doc)


@router.put(
    "/{prescription_id}",
    response_model=PrescriptionPublic,
    summary="Update prescription (doctor only, if not verified)",
    operation_id="update_prescription",
)
async def update_prescription(
    payload: PrescriptionUpdate,
    prescription_id: str = Path(..., description="Prescription ID"),
    user=Depends(role_required(ROLE_DOCTOR)),
):
    """
    Update a prescription.

    Constraints:
        - Only the doctor creator can update
        - Only if status is not 'verified' or 'cancelled'
    """
    db = get_db()
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if doc["doctor_id"] != user["_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if doc["status"] in ("verified", "cancelled"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot update")

    update_data: Dict[str, Any] = {}
    if payload.medications is not None:
        update_data["medications"] = [m.model_dump() for m in payload.medications]
    if payload.notes is not None:
        update_data["notes"] = payload.notes
    update_data["updated_at"] = datetime.now(timezone.utc)

    await db["prescriptions"].update_one({"_id": prescription_id}, {"$set": update_data})
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    return _prescription_to_public(doc)


@router.delete(
    "/{prescription_id}",
    status_code=204,
    summary="Delete prescription (doctor only, if not verified)",
    operation_id="delete_prescription",
)
async def delete_prescription(
    prescription_id: str = Path(..., description="Prescription ID"),
    user=Depends(role_required(ROLE_DOCTOR)),
):
    """
    Delete a prescription if still pending (not verified).

    Permissions:
        - Only doctor owner
    """
    db = get_db()
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if doc["doctor_id"] != user["_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if doc["status"] in ("verified", "cancelled"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete")

    await db["prescriptions"].delete_one({"_id": prescription_id})
    return None


@router.post(
    "/{prescription_id}/sign",
    response_model=PrescriptionPublic,
    summary="Sign and anchor prescription hash to Solana (doctor only)",
    operation_id="sign_prescription",
    responses={400: {"description": "Legacy parameter error or Solana submission failure"}},
)
async def sign_prescription(
    prescription_id: str = Path(..., description="Prescription ID"),
    signature: Optional[str] = Query(
        default=None,
        description="Deprecated: legacy client-provided blockchain signature. Do NOT use. The server now anchors on-chain.",
        deprecated=True,
    ),
    user=Depends(role_required(ROLE_DOCTOR)),
):
    """
    Compute a deterministic hash of the prescription data, construct a Solana transaction with a Memo
    instruction containing the hash, submit it to the network, and persist the returned transaction
    signature on the prescription. Marks prescription as 'signed'.

    Notes:
        - Requires the backend environment variable SOLANA_PAYER_PRIVATE_KEY to be configured.
        - The Memo instruction stores the SHA-256 hex digest of the prescription contents.
        - The previous API variant that accepted a client-provided `signature` query parameter is deprecated
          and no longer supported. If provided, the request will be rejected with migration guidance.
    """
    # Backward-compatibility behavior: explicitly reject legacy `signature` param with detailed guidance
    if signature is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "Deprecated parameter 'signature' detected",
                "code": "DEPRECATED_SIGNATURE_PARAM",
                "message": (
                    "The backend no longer accepts a client-provided `signature` on this endpoint. "
                    "The server now builds and submits the Solana Memo transaction itself and stores the returned signature."
                ),
                "how_to_use_now": {
                    "method": "POST",
                    "path": "/prescriptions/{prescription_id}/sign",
                    "query_params": [],
                    "body": None,
                    "auth": "Bearer JWT (doctor role)",
                },
                "required_environment": [
                    "SOLANA_PAYER_PRIVATE_KEY (base58 or JSON int array for ed25519 secret key)",
                    "SOLANA_RPC_URL (optional, defaults to https://api.devnet.solana.com)",
                ],
                "migration_notes": [
                    "Remove the `?signature=...` query parameter.",
                    "Do not sign a transaction in the browser for this step; the backend now anchors the memo on-chain.",
                    "If you must submit your own signed transaction, use POST /solana/send-transaction?signed_tx_base64=... "
                    "and manage prescription linkage separately (not recommended in v0.1).",
                ],
                "docs": {"openapi": "/docs", "websocket": "/docs/websocket"},
                "examples": {
                    "curl": "curl -X POST -H 'Authorization: Bearer <JWT>' https://<host>/prescriptions/<id>/sign"
                },
            },
        )

    db = get_db()
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if doc["doctor_id"] != user["_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if doc["status"] in ("verified", "cancelled"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot sign")
    if doc.get("status") == "signed" and doc.get("signature"):
        # Already anchored
        return _prescription_to_public(doc)

    # Compute hash of the prescription contents
    p_hash = compute_prescription_hash(doc)
    memo_text = f"rx:{prescription_id}:{p_hash}"
    print(p_hash, memo_text)  # Debug output
    # Build and send Solana transaction with Memo
    solana = SolanaService()
    try:
        tx_sig = await solana.send_memo_transaction(memo_text)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "Solana submission failed",
                "code": "SOLANA_SEND_ERROR",
                "message": f"{e}",
                "hint": "Verify SOLANA_PAYER_PRIVATE_KEY is correctly set and points to a valid ed25519 keypair.",
            },
        ) from e

    now = datetime.now(timezone.utc)
    await db["prescriptions"].update_one(
        {"_id": prescription_id},
        {
            "$set": {
                "signature": tx_sig,  # Solana transaction signature
                "prescription_hash": p_hash,  # store for audit/verification
                "status": "signed",
                "updated_at": now,
            }
        },
    )
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    # Notify doctor (self) or downstream systems
    await NotificationsService().notify_user(
        user_id=user["_id"], event="prescription_signed", payload={"id": prescription_id, "signature": tx_sig}
    )
    return _prescription_to_public(doc)


@router.post(
    "/{prescription_id}/verify",
    response_model=PrescriptionPublic,
    summary="Verify prescription (pharmacist only)",
    operation_id="verify_prescription",
)
async def verify_prescription(
    prescription_id: str = Path(..., description="Prescription ID"),
    user=Depends(role_required(ROLE_PHARMACIST)),
):
    """
    Verify a signed prescription.

    Permissions:
        - Pharmacist only
    Behavior:
        - Requires prescription status to be 'signed'
        - Sets verified_by and verified_at
    """
    db = get_db()
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if doc["status"] != "signed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Prescription is not signed")

    now = datetime.now(timezone.utc)
    await db["prescriptions"].update_one(
        {"_id": prescription_id},
        {"$set": {"status": "verified", "verified_by": user["_id"], "verified_at": now, "updated_at": now}},
    )
    doc = await db["prescriptions"].find_one({"_id": prescription_id})

    # Notify doctor who created it
    await NotificationsService().notify_user(
        user_id=doc["doctor_id"], event="prescription_verified", payload={"id": prescription_id}
    )
    return _prescription_to_public(doc)
