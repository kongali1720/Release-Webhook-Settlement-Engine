import os
import sqlite3
from contextlib import contextmanager

def database_path():
    return os.getenv("DATABASE_PATH", "settlement.db")

def connect():
    db = sqlite3.connect(
        database_path(),
        timeout=15,
        isolation_level=None
    )
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 15000")
    return db

@contextmanager
def transaction():
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def init_db():
    db = connect()
    try:
        db.executescript("""
        PRAGMA journal_mode = WAL;

        CREATE TABLE IF NOT EXISTS accounts (
            account_id TEXT PRIMARY KEY,
            currency TEXT NOT NULL,
            available INTEGER NOT NULL CHECK(available >= 0),
            held INTEGER NOT NULL CHECK(held >= 0)
        );

        CREATE TABLE IF NOT EXISTS payouts (
            payout_id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            amount INTEGER NOT NULL CHECK(amount > 0),
            currency TEXT NOT NULL,
            status TEXT NOT NULL,
            document_sha256 TEXT NOT NULL,
            idempotency_key TEXT NOT NULL UNIQUE,
            provider_ref TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS ledger_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payout_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            entry_type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            currency TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(payout_id) REFERENCES payouts(payout_id)
        );

        CREATE TABLE IF NOT EXISTS idempotency_keys (
            key TEXT PRIMARY KEY,
            request_hash TEXT NOT NULL,
            response_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS webhook_events (
            event_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            processed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_payout_account
        ON payouts(account_id);

        CREATE INDEX IF NOT EXISTS idx_ledger_payout
        ON ledger_entries(payout_id);
        """)
    finally:
        db.close()
