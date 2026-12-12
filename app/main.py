import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
import uuid
from decimal import Decimal, InvalidOperation

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile, Request
from fastapi.responses import JSONResponse
from app.db import init_db, connect, transaction
from app.ledger import hold_funds, settle_funds, release_funds
from app.idempotency import fingerprint, get_existing, save_response
from app.security import verify_signature

MAX_FILE_BYTES = 5 * 1024 * 1024
CURRENCY_PRECISION = {"USD": 2, "EUR": 2, "GBP": 2, "IDR": 0, "JPY": 0}
ALLOWED_CURRENCIES = set(CURRENCY_PRECISION)
ALLOWED_STATUSES = {"SETTLED", "REJECTED", "FAILED"}

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(
    title="Release Webhook Settlement Engine",
    version="1.0.0",
    description="Transactional cash-out and provider webhook reference API.",
    lifespan=lifespan,
)

def to_minor_units(value, currency):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise HTTPException(400, "Invalid amount")

    if not amount.is_finite() or amount <= 0:
        raise HTTPException(400, "Amount must be positive and finite")

    precision = CURRENCY_PRECISION[currency]

    if amount.as_tuple().exponent < -precision:
        raise HTTPException(
            400,
            f"Maximum precision for {currency} is {precision} decimals"
        )

    scale = 10 ** precision
    return int(amount * scale)


def money(value, currency):
    precision = CURRENCY_PRECISION[currency]
    scale = Decimal(10 ** precision)
    return f"{Decimal(value) / scale:.{precision}f}"

@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}

@app.post("/v1/cash-out/upload", status_code=202)
async def cash_out_upload(
    account_id: str = Form(...),
    amount: str = Form(...),
    currency: str = Form(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    document: UploadFile = File(...)
):
    if not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", idempotency_key):
        raise HTTPException(400, "Invalid Idempotency-Key")

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", account_id):
        raise HTTPException(400, "Invalid account ID")

    currency = currency.upper()

    if currency not in ALLOWED_CURRENCIES:
        raise HTTPException(400, "Unsupported currency")

    amount_minor = to_minor_units(amount, currency)

    digest = hashlib.sha256()
    total = 0

    while True:
        chunk = await document.read(64 * 1024)
        if not chunk:
            break

        total += len(chunk)

        if total > MAX_FILE_BYTES:
            raise HTTPException(413, "Document exceeds 5 MB")

        digest.update(chunk)

    if total == 0:
        raise HTTPException(400, "Empty document")

    document_hash = digest.hexdigest()

    request_data = {
        "account_id": account_id,
        "amount": amount_minor,
        "currency": currency,
        "document_sha256": document_hash
    }

    request_hash = fingerprint(request_data)
    payout_id = "po_" + uuid.uuid4().hex

    response = {
        "payout_id": payout_id,
        "status": "PENDING_SETTLEMENT",
        "amount": money(amount_minor, currency),
        "currency": currency,
        "document_sha256": document_hash
    }

    try:
        with transaction() as db:
            existing = get_existing(
                db, idempotency_key, request_hash
            )

            if existing:
                # Idempotent replay: return the original result with HTTP 200.
                return JSONResponse(
                    status_code=200,
                    content=existing
                )

            # Create the parent payout record before ledger entries.
            # Both operations remain inside the same atomic transaction.
            db.execute(
                """INSERT INTO payouts
                (payout_id, account_id, amount, currency,
                 status, document_sha256, idempotency_key)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    payout_id, account_id, amount_minor,
                    currency, "PENDING_SETTLEMENT",
                    document_hash, idempotency_key
                )
            )

            hold_funds(
                db, account_id, amount_minor,
                currency, payout_id
            )

            save_response(
                db, idempotency_key, request_hash, response
            )

    except ValueError as exc:
        raise HTTPException(409, str(exc))

    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(409, "Duplicate request")
        raise

    return response

@app.get("/v1/cash-out/{payout_id}")
def get_payout(payout_id: str):
    db = connect()
    try:
        payout = db.execute(
            "SELECT * FROM payouts WHERE payout_id = ?",
            (payout_id,)
        ).fetchone()

        if not payout:
            raise HTTPException(404, "Payout not found")

        entries = db.execute(
            """SELECT entry_type, amount, currency, created_at
            FROM ledger_entries WHERE payout_id = ?
            ORDER BY id""",
            (payout_id,)
        ).fetchall()

        result = dict(payout)
        result["amount"] = money(result["amount"], result["currency"])
        result["ledger"] = [
            {
                **dict(entry),
                "amount": money(entry["amount"], entry["currency"])
            }
            for entry in entries
        ]

        return result
    finally:
        db.close()

@app.post("/v1/webhooks/provider-status")
async def provider_event(
    request: Request,
    timestamp: str = Header(..., alias="X-Timestamp"),
    signature: str = Header(..., alias="X-Signature-256"),
):
    raw_body = await request.body()

    if not verify_signature(timestamp, raw_body, signature):
        raise HTTPException(401, "Invalid webhook signature")

    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid JSON")

    if not isinstance(payload, dict):
        raise HTTPException(400, "Webhook payload must be a JSON object")

    event_id = payload.get("event_id")
    payout_id = payload.get("payout_id")
    status = payload.get("status")

    if not isinstance(event_id, str) or not re.fullmatch(
        r"[A-Za-z0-9._:-]{1,128}", event_id
    ):
        raise HTTPException(400, "Invalid event ID")

    if not isinstance(payout_id, str) or not re.fullmatch(
        r"po_[a-f0-9]{32}", payout_id
    ):
        raise HTTPException(400, "Invalid payout ID")

    if not isinstance(status, str) or status not in ALLOWED_STATUSES:
        raise HTTPException(400, "Unsupported settlement status")

    payload_hash = hashlib.sha256(raw_body).hexdigest()

    try:
        with transaction() as db:
            event = db.execute(
                "SELECT payload_hash FROM webhook_events WHERE event_id = ?",
                (event_id,)
            ).fetchone()

            if event:
                if event["payload_hash"] != payload_hash:
                    raise ValueError("Event ID reused with different payload")

                return {"duplicate": True, "event_id": event_id}

            payout = db.execute(
                "SELECT * FROM payouts WHERE payout_id = ?",
                (payout_id,)
            ).fetchone()

            if not payout:
                raise LookupError("Payout not found")

            if payout["status"] != "PENDING_SETTLEMENT":
                raise ValueError("Invalid payout state transition")

            if status == "SETTLED":
                settle_funds(db, payout)
            else:
                release_funds(db, payout)

            db.execute(
                """UPDATE payouts
                SET status = ?, provider_ref = ?
                WHERE payout_id = ?""",
                (
                    status,
                    str(payload.get("provider_ref", ""))[:128],
                    payout_id
                )
            )

            db.execute(
                """INSERT INTO webhook_events
                (event_id, payload_hash)
                VALUES (?, ?)""",
                (event_id, payload_hash)
            )

    except LookupError as exc:
        raise HTTPException(404, str(exc))

    except ValueError as exc:
        raise HTTPException(409, str(exc))

    return {
        "duplicate": False,
        "event_id": event_id,
        "payout_id": payout_id,
        "status": status
    }
