import httpx
from typing import Any, Dict, Optional

from src.core.config import get_settings


class SolanaService:
    """Lightweight Solana JSON-RPC client using httpx."""

    def __init__(self, rpc_url: Optional[str] = None):
        self.rpc_url = rpc_url or get_settings().solana_rpc_url

    async def _rpc(self, method: str, params: list) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            r = await client.post(self.rpc_url, json=payload)
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"RPC error: {data['error']}")
            return data["result"]

    # PUBLIC_INTERFACE
    async def send_transaction(self, signed_transaction_base64: str, skip_preflight: bool = False) -> str:
        """Submit a base64-encoded signed transaction. Returns the transaction signature."""
        result = await self._rpc("sendTransaction", [signed_transaction_base64, {"skipPreflight": skip_preflight}])
        # result is signature string
        return result

    # PUBLIC_INTERFACE
    async def get_signature_status(self, signature: str) -> Dict[str, Any]:
        """Get signature status using getSignatureStatuses."""
        result = await self._rpc("getSignatureStatuses", [[signature]])
        # result: {'context': {'slot': ...}, 'value': [ { 'confirmationStatus': 'processed' | 'confirmed' | 'finalized', ... } ]}
        return result
