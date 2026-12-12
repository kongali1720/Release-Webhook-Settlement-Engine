import hashlib
import json
import time
import sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest

from app.db import connect, transaction
from app.security import sign_payload
from app.ledger import create_account, get_account

def submit(client, key="request-0001", amount="100.00"):
    return client.post(
        "/v1/cash-out/upload",
        data={
            "account_id": "test_account",
            "amount": amount,
            "currency": "USD"
        },
        headers={"Idempotency-Key": key},
        files={"document": ("invoice.pdf", b"test-document", "application/pdf")}
    )

def webhook(client, payout_id, status="SETTLED", event_id="event-0001"):
    payload = {
        "event_id": event_id,
        "payout_id": payout_id,
        "status": status,
        "provider_ref": "TEST-REFERENCE"
    }

    raw = json.dumps(
        payload, separators=(",", ":")
    ).encode()

    ts = str(int(time.time()))

    return client.post(
        "/v1/webhooks/provider-status",
        content=raw,
        headers={
            "X-Timestamp": ts,
            "X-Signature-256": sign_payload(
                "test-secret-that-is-at-least-32-characters",
                ts,
                raw
            ),
            "Content-Type": "application/json"
        }
    )

def test_health(client):
    assert client.get("/health").json()["status"] == "ok"

def test_cashout_holds_funds(client):
    response = submit(client)
    assert response.status_code == 202

    account = get_account("test_account")
    assert account["available"] == 990000
    assert account["held"] == 10000

def test_duplicate_idempotency_does_not_hold_twice(client):
    first = submit(client)
    second = submit(client)

    assert first.status_code == 202
    assert second.status_code == 200
    assert first.json()["payout_id"] == second.json()["payout_id"]

    account = get_account("test_account")
    assert account["held"] == 10000

def test_idempotency_key_payload_conflict(client):
    first = submit(client)
    second = submit(client, amount="200.00")

    assert first.status_code == 202
    assert second.status_code == 409

    account = get_account("test_account")
    assert account["held"] == 10000

def test_settlement_debits_held_balance(client):
    payout = submit(client).json()

    response = webhook(client, payout["payout_id"])

    assert response.status_code == 200
    assert response.json()["status"] == "SETTLED"

    account = get_account("test_account")
    assert account["available"] == 990000
    assert account["held"] == 0

def test_rejection_releases_funds(client):
    payout = submit(client).json()

    response = webhook(
        client, payout["payout_id"], "REJECTED"
    )

    assert response.status_code == 200

    account = get_account("test_account")
    assert account["available"] == 1000000
    assert account["held"] == 0

def test_duplicate_webhook_is_idempotent(client):
    payout = submit(client).json()

    first = webhook(client, payout["payout_id"])
    second = webhook(client, payout["payout_id"])

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["duplicate"] is True

def test_invalid_webhook_signature(client):
    response = client.post(
        "/v1/webhooks/provider-status",
        content=b'{"event_id":"e1"}',
        headers={
            "X-Timestamp": str(int(time.time())),
            "X-Signature-256": "sha256=invalid"
        }
    )

    assert response.status_code == 401

def test_webhook_replay_window(client):
    payout = submit(client).json()
    raw = json.dumps({
        "event_id": "old-event",
        "payout_id": payout["payout_id"],
        "status": "SETTLED"
    }).encode()

    old_ts = str(int(time.time()) - 3600)

    response = client.post(
        "/v1/webhooks/provider-status",
        content=raw,
        headers={
            "X-Timestamp": old_ts,
            "X-Signature-256": sign_payload(
                "test-secret-that-is-at-least-32-characters",
                old_ts,
                raw
            )
        }
    )

    assert response.status_code == 401

def test_duplicate_event_with_modified_payload_rejected(client):
    payout = submit(client).json()

    first = webhook(
        client, payout["payout_id"], "SETTLED", "event-unique"
    )

    assert first.status_code == 200

    # Reusing the same event ID with a different payload must be rejected.
    second = webhook(
        client, payout["payout_id"], "REJECTED", "event-unique"
    )

    assert second.status_code == 409

def test_insufficient_balance(client):
    response = submit(client, amount="20000.00")

    assert response.status_code == 409

    account = get_account("test_account")
    assert account["available"] == 1000000
    assert account["held"] == 0

def test_payout_history(client):
    payout = submit(client).json()

    response = client.get(
        f"/v1/cash-out/{payout['payout_id']}"
    )

    assert response.status_code == 200
    assert len(response.json()["ledger"]) == 1
    assert response.json()["ledger"][0]["entry_type"] == "HOLD"

def test_webhook_cannot_finalize_twice_with_new_event(client):
    payout = submit(client).json()

    first = webhook(
        client, payout["payout_id"], "SETTLED", "event-a"
    )

    second = webhook(
        client, payout["payout_id"], "REJECTED", "event-b"
    )

    assert first.status_code == 200
    assert second.status_code == 409

def test_idr_uses_zero_decimal_minor_units(client):
    create_account("idr_account", "IDR", 1000000)

    response = client.post(
        "/v1/cash-out/upload",
        data={
            "account_id": "idr_account",
            "amount": "1500",
            "currency": "IDR"
        },
        headers={"Idempotency-Key": "idr-request-0001"},
        files={"document": ("invoice.pdf", b"test", "application/pdf")}
    )

    assert response.status_code == 202
    data = response.json()
    assert data["amount"] == "1500"
    assert data["currency"] == "IDR"

    db = connect()
    try:
        row = db.execute(
            "SELECT amount FROM payouts WHERE payout_id = ?",
            (data["payout_id"],)
        ).fetchone()
        assert row["amount"] == 1500
    finally:
        db.close()


def test_jpy_uses_zero_decimal_minor_units(client):
    create_account("jpy_account", "JPY", 1000000)

    response = client.post(
        "/v1/cash-out/upload",
        data={
            "account_id": "jpy_account",
            "amount": "2500",
            "currency": "JPY"
        },
        headers={"Idempotency-Key": "jpy-request-0001"},
        files={"document": ("invoice.pdf", b"test", "application/pdf")}
    )

    assert response.status_code == 202
    data = response.json()
    assert data["amount"] == "2500"
    assert data["currency"] == "JPY"

    db = connect()
    try:
        row = db.execute(
            "SELECT amount FROM payouts WHERE payout_id = ?",
            (data["payout_id"],)
        ).fetchone()
        assert row["amount"] == 2500
    finally:
        db.close()


def test_idr_fractional_amount_is_rejected(client):
    response = client.post(
        "/v1/cash-out/upload",
        data={
            "account_id": "test_account",
            "amount": "100.50",
            "currency": "IDR"
        },
        headers={"Idempotency-Key": "idr-fraction-001"},
        files={"document": ("invoice.pdf", b"test", "application/pdf")}
    )

    assert response.status_code == 400


def test_webhook_rejects_non_object_json(client):
    raw = b"[]"
    ts = str(int(time.time()))

    response = client.post(
        "/v1/webhooks/provider-status",
        content=raw,
        headers={
            "X-Timestamp": ts,
            "X-Signature-256": sign_payload(
                "test-secret-that-is-at-least-32-characters",
                ts,
                raw
            ),
            "Content-Type": "application/json"
        }
    )

    assert response.status_code == 400

def test_concurrent_cashouts_cannot_overspend(client):
    create_account("race_account", "USD", 5000)

    def send_request(index):
        return client.post(
            "/v1/cash-out/upload",
            data={
                "account_id": "race_account",
                "amount": "20.00",
                "currency": "USD"
            },
            headers={"Idempotency-Key": f"race-key-{index:04d}"},
            files={
                "document": (
                    "invoice.pdf",
                    b"concurrent-test",
                    "application/pdf"
                )
            }
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        responses = list(executor.map(send_request, range(8)))

    statuses = [response.status_code for response in responses]

    assert statuses.count(202) == 2
    assert statuses.count(409) == 6

    account = get_account("race_account")
    assert account["available"] == 1000
    assert account["held"] == 4000

    db = connect()
    try:
        payout_count = db.execute(
            "SELECT COUNT(*) FROM payouts WHERE account_id = ?",
            ("race_account",)
        ).fetchone()[0]

        ledger_count = db.execute(
            """SELECT COUNT(*) FROM ledger_entries
            WHERE account_id = ? AND entry_type = 'HOLD'""",
            ("race_account",)
        ).fetchone()[0]

        assert payout_count == 2
        assert ledger_count == 2
    finally:
        db.close()


def test_concurrent_same_idempotency_key_creates_one_payout(client):
    def send_request(_):
        return client.post(
            "/v1/cash-out/upload",
            data={
                "account_id": "test_account",
                "amount": "100.00",
                "currency": "USD"
            },
            headers={"Idempotency-Key": "concurrent-same-key"},
            files={
                "document": (
                    "invoice.pdf",
                    b"same-concurrent-document",
                    "application/pdf"
                )
            }
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        responses = list(executor.map(send_request, range(8)))

    statuses = [response.status_code for response in responses]

    assert statuses.count(202) == 1
    assert statuses.count(200) == 7

    payout_ids = {response.json()["payout_id"] for response in responses}
    assert len(payout_ids) == 1

    account = get_account("test_account")
    assert account["available"] == 990000
    assert account["held"] == 10000

    db = connect()
    try:
        count = db.execute(
            "SELECT COUNT(*) FROM payouts WHERE idempotency_key = ?",
            ("concurrent-same-key",)
        ).fetchone()[0]
        assert count == 1
    finally:
        db.close()


def test_database_rejects_negative_account_balance(client):
    db = connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE accounts SET available = -1 WHERE account_id = ?",
                ("test_account",)
            )
    finally:
        db.close()

    account = get_account("test_account")
    assert account["available"] == 1000000


def test_database_enforces_ledger_payout_foreign_key(client):
    db = connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """INSERT INTO ledger_entries
                (payout_id, account_id, entry_type, amount, currency)
                VALUES (?, ?, ?, ?, ?)""",
                ("po_missing", "test_account", "HOLD", 100, "USD")
            )
    finally:
        db.close()


def test_transaction_rolls_back_on_exception(client):
    original = get_account("test_account")

    with pytest.raises(RuntimeError):
        with transaction() as db:
            db.execute(
                """UPDATE accounts
                SET available = available - 100
                WHERE account_id = ?""",
                ("test_account",)
            )
            raise RuntimeError("Simulated transaction failure")

    account = get_account("test_account")
    assert account["available"] == original["available"]
    assert account["held"] == original["held"]

def test_concurrent_webhooks_finalize_payout_once(client):
    payout = submit(client).json()

    def send_event(event_id):
        return webhook(
            client,
            payout["payout_id"],
            "SETTLED",
            event_id
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(
            send_event,
            ["concurrent-event-a", "concurrent-event-b"]
        ))

    statuses = sorted(response.status_code for response in responses)

    assert statuses == [200, 409]

    account = get_account("test_account")
    assert account["available"] == 990000
    assert account["held"] == 0

    db = connect()
    try:
        payout_row = db.execute(
            "SELECT status FROM payouts WHERE payout_id = ?",
            (payout["payout_id"],)
        ).fetchone()

        event_count = db.execute(
            "SELECT COUNT(*) FROM webhook_events"
        ).fetchone()[0]

        settlement_count = db.execute(
            """SELECT COUNT(*) FROM ledger_entries
            WHERE payout_id = ? AND entry_type = 'SETTLE_DEBIT'""",
            (payout["payout_id"],)
        ).fetchone()[0]
    finally:
        db.close()

    assert payout_row["status"] == "SETTLED"
    assert event_count == 1
    assert settlement_count == 1


def test_webhook_failure_rolls_back_settlement_and_event(client):
    payout = submit(client).json()

    db = connect()
    try:
        db.execute(
            """
            CREATE TRIGGER reject_webhook_event
            BEFORE INSERT ON webhook_events
            BEGIN
                SELECT RAISE(ABORT, 'simulated event persistence failure');
            END
            """
        )
    finally:
        db.close()

    with pytest.raises(sqlite3.IntegrityError):
        webhook(
            client,
            payout["payout_id"],
            "SETTLED",
            "rollback-event-001"
        )

    account = get_account("test_account")
    assert account["available"] == 990000
    assert account["held"] == 10000

    db = connect()
    try:
        payout_row = db.execute(
            "SELECT status FROM payouts WHERE payout_id = ?",
            (payout["payout_id"],)
        ).fetchone()

        event_count = db.execute(
            "SELECT COUNT(*) FROM webhook_events"
        ).fetchone()[0]

        settlement_count = db.execute(
            """SELECT COUNT(*) FROM ledger_entries
            WHERE payout_id = ? AND entry_type = 'SETTLE_DEBIT'""",
            (payout["payout_id"],)
        ).fetchone()[0]
    finally:
        db.close()

    assert payout_row["status"] == "PENDING_SETTLEMENT"
    assert event_count == 0
    assert settlement_count == 0
