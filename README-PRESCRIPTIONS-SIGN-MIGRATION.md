# Prescription Sign Endpoint Migration (post anchoring refactor)

Summary
- The endpoint `POST /prescriptions/{prescription_id}/sign` no longer accepts a client-provided `?signature=...` query parameter.
- The backend now computes a deterministic hash of the prescription, builds a Solana Memo transaction, signs it using a backend keypair, submits it, and stores the returned signature.

What changed
- Old behavior: Frontend computed/obtained a Solana transaction signature and sent it to the backend via `?signature=...` to attach to the prescription.
- New behavior: Backend owns the transaction submission step. No query/body parameters are required. Just `POST` the endpoint with a doctor’s JWT.

How to use now
- Method: POST
- Path: `/prescriptions/{prescription_id}/sign`
- Query: none
- Body: none
- Auth: Bearer JWT (role=doctor)

Example
```
curl -X POST \
  -H "Authorization: Bearer <JWT>" \
  https://<host>/prescriptions/<id>/sign
```

Environment requirements
- SOLANA_PAYER_PRIVATE_KEY (REQUIRED)
  - Base58-encoded 64-byte ed25519 secret key, or a JSON array of integers (Phantom/solana-keygen export).
- SOLANA_RPC_URL (optional; defaults to https://api.devnet.solana.com)

Error handling
- If the legacy `?signature=` parameter is present, the API returns HTTP 400 with code `DEPRECATED_SIGNATURE_PARAM` and a structured payload explaining the migration steps.
- If Solana submission fails (e.g., invalid key), the API returns HTTP 400 with code `SOLANA_SEND_ERROR` and a hint for remediation.

Migration notes for frontend clients
- Remove the `?signature=...` query param from calls to `/prescriptions/{id}/sign`.
- Do not sign a transaction in the browser for this step; the backend anchors the memo on-chain now.
- If you must submit your own signed transaction for other reasons, use:
  - `POST /solana/send-transaction?signed_tx_base64=<base64>` to submit to the network,
  - then manage prescription linkage yourself (not recommended in v0.1).

Related docs
- OpenAPI/Swagger: `/docs`
- WebSocket usage: `/docs/websocket`
