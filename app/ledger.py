from app.db import transaction

def create_account(account_id, currency, opening_balance):
    if opening_balance < 0:
        raise ValueError("Opening balance cannot be negative")

    with transaction() as db:
        db.execute(
            """INSERT INTO accounts
            (account_id, currency, available, held)
            VALUES (?, ?, ?, 0)""",
            (account_id, currency, opening_balance)
        )

def get_account(account_id):
    from app.db import connect
    db = connect()
    try:
        row = db.execute(
            "SELECT * FROM accounts WHERE account_id = ?",
            (account_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        db.close()

def record_entry(db, payout_id, account_id, entry_type, amount, currency):
    db.execute(
        """INSERT INTO ledger_entries
        (payout_id, account_id, entry_type, amount, currency)
        VALUES (?, ?, ?, ?, ?)""",
        (payout_id, account_id, entry_type, amount, currency)
    )

def hold_funds(db, account_id, amount, currency, payout_id):
    result = db.execute(
        """UPDATE accounts
        SET available = available - ?,
            held = held + ?
        WHERE account_id = ?
          AND currency = ?
          AND available >= ?""",
        (amount, amount, account_id, currency, amount)
    )

    if result.rowcount != 1:
        raise ValueError("Insufficient balance or account unavailable")

    record_entry(
        db, payout_id, account_id, "HOLD", amount, currency
    )

def settle_funds(db, payout):
    amount = payout["amount"]

    result = db.execute(
        """UPDATE accounts
        SET held = held - ?
        WHERE account_id = ? AND held >= ?""",
        (amount, payout["account_id"], amount)
    )

    if result.rowcount != 1:
        raise ValueError("Ledger held balance inconsistency")

    record_entry(
        db, payout["payout_id"], payout["account_id"],
        "SETTLE_DEBIT", amount, payout["currency"]
    )

def release_funds(db, payout):
    amount = payout["amount"]

    result = db.execute(
        """UPDATE accounts
        SET held = held - ?,
            available = available + ?
        WHERE account_id = ? AND held >= ?""",
        (amount, amount, payout["account_id"], amount)
    )

    if result.rowcount != 1:
        raise ValueError("Ledger held balance inconsistency")

    record_entry(
        db, payout["payout_id"], payout["account_id"],
        "RELEASE", amount, payout["currency"]
    )
