import asyncio
import base64
import json
from typing import Any, Dict, List, Sequence, Union, Optional

import base58
from solders.hash import Hash
from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction import Transaction
from solana.rpc.async_api import AsyncClient
from solana.rpc.types import TxOpts

from src.core.config import get_settings


# A flexible input type for signatures accepted by public APIs in this service.
SignatureInput = Union[str, Signature, Sequence[Union[str, Signature]]]


class SolanaService:
    """
    Lightweight Solana client built on official 'solana' AsyncClient for RPC and 'solders' for
    keypairs, instructions, messages, and transactions.

    IMPORTANT:
    - This service exclusively uses solders-native Transaction types for assembly, signing and serialization.
    - Query/status calls to the RPC strictly use List[solders.signature.Signature] as required by newer clients.
    """

    def __init__(self, rpc_url: Optional[str] = None):
        self.rpc_url = rpc_url or get_settings().solana_rpc_url

    # PUBLIC_INTERFACE
    async def send_transaction(self, signed_transaction_base64: str, skip_preflight: bool = False) -> str:
        """
        Submit a base64-encoded signed transaction using AsyncClient.send_raw_transaction.

        Args:
            signed_transaction_base64: Base64-encoded signed transaction bytes.
            skip_preflight: Whether to skip preflight checks.

        Returns:
            The transaction signature as a string.
        """
        raw = base64.b64decode(signed_transaction_base64)
        async with AsyncClient(self.rpc_url) as client:
            resp = await client.send_raw_transaction(raw, opts=TxOpts(skip_preflight=skip_preflight))
        # Normalize return across possible structures
        if isinstance(resp, dict):
            # Older return shape
            return str(resp.get("result") or resp.get("value"))
        # Newer Typed RPC response: resp.value is the signature string
        try:
            return str(resp.value)
        except Exception:
            # Fallback to stringification
            return str(resp)

    # PUBLIC_INTERFACE
    async def get_signature_status(self, signatures: SignatureInput) -> Dict[str, Any]:
        """
        Get signature status using AsyncClient.get_signature_statuses.

        Input typing:
            - Accepts one of:
                * str (base58 signature string)
                * solders.signature.Signature
                * Sequence of str or Signature
            - Internally coerces to List[Signature] using solders.Signature.from_string()

        Args:
            signatures: Transaction signature(s) to query.

        Returns:
            A JSON-serializable dictionary with the RPC result payload.
        """
        sig_list = self._ensure_signature_list(signatures)
        async with AsyncClient(self.rpc_url) as client:
            # IMPORTANT: pass List[Signature] (not List[str]) to the RPC call
            resp = await client.get_signature_statuses(sig_list)

        # Try to normalize to a JSON-serializable dict in a compatible way.
        # Prefer typed object conversion when available.
        # Commonly: resp has 'value' (list) and 'context'.
        try:
            # Structured typed response
            value_list = []
            for v in resp.value:  # type: ignore[attr-defined]
                if v is None:
                    value_list.append(None)
                else:
                    # Most typed objects provide to_json(); otherwise fall back to __dict__
                    if hasattr(v, "to_json"):
                        value_list.append(json.loads(v.to_json()))
                    else:
                        # Best-effort: build dict from attributes commonly used
                        d: Dict[str, Any] = {}
                        for attr in dir(v):
                            if attr.startswith("_"):
                                continue
                            try:
                                val = getattr(v, attr)
                            except Exception:
                                continue
                            # skip callables
                            if callable(val):
                                continue
                            d[attr] = val
                        value_list.append(d)
            context = getattr(resp, "context", None)  # type: ignore[attr-defined]
            # context may be a typed object; try to jsonify
            if hasattr(context, "to_json"):
                context_json = json.loads(context.to_json())
            elif isinstance(context, dict):
                context_json = context
            else:
                # Basic best-effort
                context_json = {"slot": getattr(context, "slot", None)}
            return {"context": context_json, "value": value_list}
        except Exception:
            # Attempt dict-style (legacy)
            if isinstance(resp, dict):
                return resp
            # Last resort: return stringified object
            return {"raw": str(resp)}

    def _coerce_one_signature(self, sig: Union[str, Signature]) -> Signature:
        """
        Coerce a single signature (str or Signature) to a solders.signature.Signature with validation.
        """
        if isinstance(sig, Signature):
            return sig
        if isinstance(sig, str):
            s = sig.strip()
            if not s:
                raise ValueError("Signature string cannot be empty.")
            try:
                return Signature.from_string(s)
            except Exception as e:
                raise ValueError(f"Invalid signature format; expected base58 string. Error: {e}") from e
        raise TypeError(f"Unsupported signature type: {type(sig)!r}. Expected str or solders.signature.Signature.")

    def _ensure_signature_list(self, signatures: SignatureInput) -> List[Signature]:
        """
        Normalize and validate input into a non-empty List[Signature].

        Accepts:
            - str
            - Signature
            - Sequence[Union[str, Signature]]
        """
        # Single items
        if isinstance(signatures, (str, Signature)):
            coerced = self._coerce_one_signature(signatures)
            return [coerced]

        # Sequences
        if isinstance(signatures, Sequence):
            if len(signatures) == 0:
                raise ValueError("Signature list cannot be empty.")
            result: List[Signature] = []
            for item in signatures:
                result.append(self._coerce_one_signature(item))
            return result

        raise TypeError(
            "Invalid signatures input. Provide a str, a solders.signature.Signature, "
            "or a sequence of str/Signature."
        )

    async def _get_latest_blockhash(self) -> Hash:
        """
        Fetch the latest finalized blockhash as a solders.hash.Hash.
        """
        async with AsyncClient(self.rpc_url) as client:
            resp = await client.get_latest_blockhash()  # usually has .value.blockhash
        # Normalize blockhash
        try:
            # Typed response (string or Hash-like)
            blockhash_str = str(resp.value.blockhash)  # type: ignore[attr-defined]
            return Hash.from_string(blockhash_str)
        except Exception:
            # Dict-like legacy
            try:
                blockhash_str = resp["result"]["value"]["blockhash"]  # type: ignore[index]
                return Hash.from_string(blockhash_str)
            except Exception as e:  # pragma: no cover - defensive
                raise RuntimeError(f"Unable to parse latest blockhash: {e}") from e

    def _parse_keypair_from_env(self, key_raw: str) -> Keypair:
        """
        Parse a Keypair from env value that can be:
          - base58 string (standard 64-byte ed25519 secret key)
          - JSON array of ints (as Phantom export or solana-keygen)
        """
        if not key_raw or not key_raw.strip():
            raise RuntimeError(
                "SOLANA_PAYER_PRIVATE_KEY is not configured. Set it to a base58 secret key or JSON int array."
            )
        key_raw = key_raw.strip()
        # Try JSON array first
        if key_raw.startswith("["):
            try:
                arr = json.loads(key_raw)
                if not isinstance(arr, list):
                    raise ValueError("expected list")
                b = bytes(int(x) & 0xFF for x in arr)
                return Keypair.from_bytes(b)
            except Exception as e:
                raise RuntimeError(f"Invalid SOLANA_PAYER_PRIVATE_KEY JSON array: {e}") from e
        # Fallback to base58
        try:
            secret = base58.b58decode(key_raw)
            return Keypair.from_bytes(secret)
        except Exception as e:
            raise RuntimeError(f"Invalid SOLANA_PAYER_PRIVATE_KEY base58 string: {e}") from e

    def _serialize_tx_bytes(self, tx: Transaction) -> bytes:
        """
        Serialize a solders.transaction.Transaction into bytes acceptable by send_raw_transaction.

        Strategy (solders-only):
          - Prefer tx.serialize(require_all_signatures=True) if available.
          - Then try tx.serialize() without arguments.
          - Then try tx.to_bytes().
          - Then try bytes(tx).

        Returns:
          Raw bytes of the signed transaction.

        Raises:
          RuntimeError if no serialization method is available.
        """
        # 1) serialize(require_all_signatures=True) or serialize()
        if hasattr(tx, "serialize"):
            try:
                # Try with require_all_signatures=True
                b = tx.serialize(require_all_signatures=True)  # type: ignore[call-arg, attr-defined]
                if isinstance(b, (bytes, bytearray)):
                    return bytes(b)
            except TypeError:
                # Some implementations don't accept the argument; try without
                try:
                    b2 = tx.serialize()  # type: ignore[attr-defined]
                    if isinstance(b2, (bytes, bytearray)):
                        return bytes(b2)
                except Exception:
                    pass
            except Exception:
                pass

        # 2) to_bytes (alternative on some solders versions)
        if hasattr(tx, "to_bytes"):
            try:
                b3 = tx.to_bytes()  # type: ignore[attr-defined]
                if isinstance(b3, (bytes, bytearray)):
                    return bytes(b3)
            except Exception:
                pass

        # 3) bytes(tx) via __bytes__
        try:
            b4 = bytes(tx)
            if isinstance(b4, (bytes, bytearray)) and len(b4) > 0:
                return bytes(b4)
        except Exception:
            pass

        raise RuntimeError(
            "Unable to serialize solders Transaction to bytes using solders-native methods. "
            "Ensure your solders version provides serialize(), to_bytes(), or __bytes__."
        )

    async def _confirm_signature(
        self,
        signature: Union[str, Signature],
        timeout_s: float = 30.0,
        poll_interval_s: float = 0.5,
    ) -> None:
        """
        Poll get_signature_statuses until the signature is confirmed/finalized or timeout occurs.

        Args:
            signature: transaction signature (str or solders.signature.Signature)
            timeout_s: max seconds to wait
            poll_interval_s: delay between polls

        Raises:
            TimeoutError if confirmation not achieved within timeout
            RuntimeError if the RPC indicates an error in the status
            ValueError/TypeError for invalid signature input
        """
        sig_list = self._ensure_signature_list(signature)
        deadline = asyncio.get_event_loop().time() + timeout_s
        async with AsyncClient(self.rpc_url) as client:
            while True:
                # IMPORTANT: Pass List[Signature] to RPC call
                resp = await client.get_signature_statuses(sig_list)
                status_obj = None
                try:
                    # Typed response path
                    status_obj = resp.value[0]  # type: ignore[attr-defined]
                except Exception:
                    # dict path
                    if isinstance(resp, dict):
                        try:
                            status_obj = resp["result"]["value"][0]  # type: ignore[index]
                        except Exception:
                            status_obj = None

                # If we have status, check confirmation and error fields
                if status_obj is not None:
                    # Try robustly reading fields from typed object or dict
                    err = None
                    confirmation_status = None
                    confirmations = None

                    # Typed object handling
                    if hasattr(status_obj, "err"):
                        err = getattr(status_obj, "err")
                    if hasattr(status_obj, "confirmation_status"):
                        confirmation_status = getattr(status_obj, "confirmation_status")
                        # Some typed enums/objects stringify meaningfully
                        if not isinstance(confirmation_status, str):
                            confirmation_status = str(confirmation_status)
                    if hasattr(status_obj, "confirmations"):
                        confirmations = getattr(status_obj, "confirmations")

                    # Dict handling
                    if isinstance(status_obj, dict):
                        err = status_obj.get("err")
                        confirmation_status = status_obj.get("confirmationStatus") or status_obj.get(
                            "confirmation_status"
                        )
                        confirmations = status_obj.get("confirmations")

                    if err:
                        raise RuntimeError(f"Transaction error: {err}")

                    if confirmation_status in ("confirmed", "finalized"):
                        return
                    # Some RPC nodes provide 'confirmations' integer; accept >= 1 as confirmed.
                    if isinstance(confirmations, int) and confirmations >= 1:
                        return
                    # We'll keep polling otherwise.
                # Check timeout
                now = asyncio.get_event_loop().time()
                if now >= deadline:
                    raise TimeoutError(f"Timed out waiting for confirmation of signature {sig_list[0]}")
                await asyncio.sleep(poll_interval_s)

    # PUBLIC_INTERFACE
    async def send_memo_transaction(self, memo_text: str) -> str:
        """
        Assemble, sign, serialize, and submit a legacy (non-v0) Memo transaction using solders types only.

        Behavior:
            - Constructs a Memo instruction (no accounts).
            - Creates and signs a Transaction via solders.Transaction.new_signed_with_payer() using the payer keypair.
            - Serializes and sends bytes via AsyncClient.send_raw_transaction().
            - Waits for confirmation (confirmed/finalized) before returning.
            - Returns the transaction signature string.

        Notes:
            - This method does NOT use VersionedMessage or VersionedTransaction.
            - It is suitable for simple Memo-style transactions with no address lookup tables.
        """
        settings = get_settings()
        payer = self._parse_keypair_from_env(settings.solana_payer_private_key)
        fee_payer_pub = payer.pubkey()
        recent_blockhash = await self._get_latest_blockhash()

        # Prepare Memo instruction (no accounts required)
        memo_program_id = Pubkey.from_string("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr")
        instruction = Instruction(program_id=memo_program_id, accounts=[], data=memo_text.encode("utf-8"))

        # Create and sign Transaction directly with the payer (no versioned message/tx)
        tx = Transaction.new_signed_with_payer(
            [instruction],
            fee_payer_pub,
            [payer],
            recent_blockhash,
        )

        # Serialize transaction bytes using solders-only serializer
        raw_tx: bytes = self._serialize_tx_bytes(tx)

        # Submit using AsyncClient
        async with AsyncClient(self.rpc_url) as client:
            resp = await client.send_raw_transaction(raw_tx)

        # Normalize signature from response
        signature: Optional[str] = None
        if isinstance(resp, dict):
            signature = str(resp.get("result") or resp.get("value"))
        else:
            try:
                signature = str(resp.value)  # type: ignore[attr-defined]
            except Exception:
                signature = str(resp)

        if not signature or signature in ("None", ""):
            raise RuntimeError(f"send_raw_transaction did not return a valid signature: {resp}")

        # Confirm the transaction before returning
        await self._confirm_signature(signature)

        return signature
