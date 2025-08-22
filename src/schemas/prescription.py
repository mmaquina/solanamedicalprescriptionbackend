from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class MedicationItem(BaseModel):
    name: str = Field(..., description="Medication name")
    dosage: str = Field(..., description="Dosage instructions")
    quantity: str = Field(..., description="Quantity/units")


class PrescriptionBase(BaseModel):
    patient_name: str = Field(..., description="Patient full name")
    patient_dob: str = Field(..., description="Patient date of birth (ISO or freeform)")
    medications: List[MedicationItem] = Field(..., description="List of medications")
    notes: Optional[str] = Field(None, description="Optional notes")


class PrescriptionCreate(PrescriptionBase):
    pass


class PrescriptionUpdate(BaseModel):
    medications: Optional[List[MedicationItem]] = Field(None, description="List of medications")
    notes: Optional[str] = Field(None, description="Optional notes")


class PrescriptionPublic(PrescriptionBase):
    id: str = Field(..., description="Prescription ID")
    doctor_id: str = Field(..., description="Doctor user ID")
    status: str = Field(..., description="Status: created|signed|verified|cancelled")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last updated timestamp")
    signature: Optional[str] = Field(None, description="Blockchain transaction signature")
    verified_by: Optional[str] = Field(None, description="Pharmacist user ID who verified")
    verified_at: Optional[datetime] = Field(None, description="Verification time")
