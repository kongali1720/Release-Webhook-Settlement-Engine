import os
from app.db import init_db
from app.ledger import create_account

if os.getenv("APP_ENV") != "development":
    raise SystemExit("Set APP_ENV=development to create demo funds.")

init_db()

try:
    create_account("demo_usd", "USD", 1_000_000)
    print("Created DEMO account: demo_usd / USD 10,000.00")
except Exception as exc:
    print("Account not created:", exc)
