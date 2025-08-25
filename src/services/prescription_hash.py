import hashlib
import json
from typing import Any, Dict, List


def _canonicalize_medications(meds: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Return a canonicalized list of medications ensuring field order and types are normalized.
    Sorting is not applied because list order is meaningful; we only normalize keys.
    """
    normalized: List[Dict[str, Any]] = []
    for m in meds:
        normalized.append(
            {
                "name": str(m.get("name", "")),
                "dosage": str(m.get("dosage", "")),
                "quantity": str(m.get("quantity", "")),
            }
        )
    return normalized


# PUBLIC_INTERFACE
def compute_prescription_hash(doc: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex hash of the prescription core fields.

    The hash is based on the immutable business-relevant fields and excludes transient fields
    like timestamps or blockchain metadata.

    Fields used:
      - id (_id)
      - doctor_id
      - patient_name
      - patient_dob
      - medications (name, dosage, quantity)
      - notes

    Returns:
        Hex string of the SHA-256 digest.
    """
    payload = {
        "id": str(doc.get("_id") or doc.get("id") or ""),
        "doctor_id": str(doc.get("doctor_id", "")),
        "patient_name": str(doc.get("patient_name", "")),
        "patient_dob": str(doc.get("patient_dob", "")),
        "medications": _canonicalize_medications(doc.get("medications", [])),
        "notes": (None if doc.get("notes") is None else str(doc.get("notes"))),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
