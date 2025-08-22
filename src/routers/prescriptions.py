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
    summary="Attach blockchain signature to prescription (doctor only)",
    operation_id="sign_prescription",
)
async def sign_prescription(
    prescription_id: str = Path(..., description="Prescription ID"),
    signature: str = Query(..., description="Blockchain transaction signature (base58/hex)"),
    user=Depends(role_required(ROLE_DOCTOR)),
):
    """
    Attach blockchain signature to the prescription and mark it as 'signed'.
    """
    db = get_db()
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if doc["doctor_id"] != user["_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if doc["status"] in ("verified", "cancelled"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot sign")

    now = datetime.now(timezone.utc)
    await db["prescriptions"].update_one(
        {"_id": prescription_id},
        {"$set": {"signature": signature, "status": "signed", "updated_at": now}},
    )
    doc = await db["prescriptions"].find_one({"_id": prescription_id})
    # notify pharmacist pool (for demo we won't target specific pharmacists)
    # In real scenario, map pharmacists to notifications; here we only notify the doctor
    await NotificationsService().notify_user(
        user_id=user["_id"], event="prescription_signed", payload={"id": prescription_id, "signature": signature}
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
