from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.core.security import ROLE_DOCTOR, ROLE_PHARMACIST, role_required
from src.services.solana_service import SolanaService

router = APIRouter()


@router.post(
    "/send-transaction",
    summary="Send a signed transaction to Solana",
    operation_id="solana_send_transaction",
    responses={200: {"description": "Transaction signature returned"}},
)
async def send_transaction(
    signed_tx_base64: str = Query(..., description="Base64-encoded signed transaction"),
    user=Depends(role_required(ROLE_DOCTOR, ROLE_PHARMACIST)),
):
    """
    Submit a base64-encoded signed transaction using JSON-RPC sendTransaction.

    Returns:
        JSON with 'signature' (string).
    """
    service = SolanaService()
    try:
        sig = await service.send_transaction(signed_tx_base64)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    return {"signature": sig}


@router.get(
    "/tx/{signature}",
    summary="Get Solana transaction signature status",
    operation_id="solana_get_signature_status",
)
async def get_signature_status(signature: str, user=Depends(role_required(ROLE_DOCTOR, ROLE_PHARMACIST))):
    """
    Query getSignatureStatuses for a transaction signature.

    Returns:
        JSON RPC result payload.
    """
    service = SolanaService()
    try:
        result = await service.get_signature_status(signature)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    return result
