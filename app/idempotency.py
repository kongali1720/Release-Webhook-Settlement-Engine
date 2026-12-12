import hashlib
import json

def fingerprint(data: dict) -> str:
    canonical = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":")
    ).encode()

    return hashlib.sha256(canonical).hexdigest()

def get_existing(db, key, request_hash):
    row = db.execute(
        "SELECT * FROM idempotency_keys WHERE key = ?",
        (key,)
    ).fetchone()

    if not row:
        return None

    if row["request_hash"] != request_hash:
        raise ValueError(
            "Idempotency key reused with different request"
        )

    return json.loads(row["response_json"])

def save_response(db, key, request_hash, response):
    db.execute(
        """INSERT INTO idempotency_keys
        (key, request_hash, response_json)
        VALUES (?, ?, ?)""",
        (
            key,
            request_hash,
            json.dumps(response, sort_keys=True)
        )
    )
