<p align="center">
  <img src="https://raw.githubusercontent.com/kongali1720/KongWallet-Payment-Gateway-API/main/kop_surat.jpg" width="100%" alt="KONGALI1720 Official Header">
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/kongali1720/kongali1720/main/kongali1720-github-profile-banner.png" width="100%" alt="KONGALI1720 Banner">
</p>

<h1 align="center">Release Webhook Settlement Engine</h1>

<p align="center">
  <strong>Cash-Out Orchestration · Ledger Management · Secure Webhook Settlement</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-1.0.0-84CC16?style=for-the-badge">
  <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python">
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi">
  <img src="https://img.shields.io/badge/Security-HMAC--SHA256-DC2626?style=for-the-badge">
  <img src="https://img.shields.io/badge/Tests-Pytest-16A34A?style=for-the-badge">
</p>

---

## Overview

Release Webhook Settlement Engine is a Python FastAPI reference implementation for cash-out orchestration, ledger operations, document processing, and authenticated provider webhook settlement.

### Core Capabilities

- Cash-out request orchestration.
- Ledger HOLD / RELEASE / SETTLE_DEBIT.
- Idempotency and duplicate request protection.
- Multipart document upload.
- SHA-256 document integrity verification.
- HMAC-SHA256 webhook authentication.
- Provider event deduplication.
- CSV / JSON batch processing design.
- SWIFT MT103 / UETR references.
- ISO 20022 pacs.008 / CBPR+ references.

> This repository is an engineering reference project. It does not represent live bank connectivity, SWIFT certification, confirmed funds, or an operational payment network.

## Architecture

```mermaid
flowchart TD
    A[Client / Sender] --> B[FastAPI Cash Out API]
    B --> C{Idempotency Check}
    C -->|Duplicate| D[Return Stored Response]
    C -->|New Request| E[Validate Request]
    E --> F{Validation Passed?}
    F -->|No| G[Reject Request]
    F -->|Yes| H[Ledger HOLD]
    H --> I[PENDING_SETTLEMENT]
    I --> J[Provider Webhook]
    J --> K{Settlement Status}
    K -->|SETTLED| L[SETTLE_DEBIT]
    K -->|REJECTED / FAILED| M[RELEASE]
```

## Ledger Operations

| Operation | Available Balance | Held Balance |
|---|---|---|
| HOLD | Decrease | Increase |
| SETTLE_DEBIT | No further change | Decrease |
| RELEASE | Increase | Decrease |

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| POST | `/v1/cash-out/upload` | Upload cash-out request |
| POST | `/v1/cash-out/{payout_id}/finalize` | Finalize payout |
| GET | `/v1/cash-out/{payout_id}` | Retrieve payout |
| POST | `/v1/webhooks/provider-status` | Receive signed webhook |
| GET | `/v1/webhooks/state` | Inspect development state |

These are intended interface references; verify actual application routes before integration.

## Technology Stack

- Python 3.12+
- FastAPI
- Uvicorn
- Pytest
- HMAC-SHA256
- SHA-256
- SWIFT MT103 / UETR references
- ISO 20022 pacs.008 references

## Quick Start

```bash
git clone https://github.com/kongali1720/Release-Webhook-Settlement-Engine.git
cd Release-Webhook-Settlement-Engine

python3 -m venv .venv
source .venv/bin/activate

pip install fastapi uvicorn python-multipart pytest httpx
```

Configure a development webhook secret:

```bash
export PROVIDER_WEBHOOK_SECRET="replace-with-random-development-secret"
```

Start the API:

```bash
uvicorn provider_webhook_api:app --reload --host 127.0.0.1 --port 8001
```

Run tests:

```bash
pytest -v
```

## Security

- HMAC signature verification.
- Timestamp validation and replay protection.
- Idempotency enforcement.
- Webhook event deduplication.
- File-size and content validation.
- Secure secret management.
- Atomic ledger transactions.
- Audit logging.
- Authentication and authorization.
- Settlement reconciliation.

Provider timeouts must not automatically release held funds. Reconciliation is necessary to determine the actual external transaction outcome.

## SWIFT and ISO 20022 References

- SWIFT MT103: Customer Credit Transfer.
- UETR: Unique End-to-end Transaction Reference.
- ISO 20022 pacs.008: FI-to-FI Customer Credit Transfer.
- CBPR+: Cross-border payment usage guidelines.

Official resources:

- https://www.swift.com/
- https://www.iso20022.org/

These are standards references, not evidence of actual bank or payment network integration.

## Development Roadmap

- [x] SQLite transactional ledger foundation.
- [x] Atomic HOLD / RELEASE / SETTLE_DEBIT operations.
- [x] Idempotency key and payload fingerprint foundation.
- [x] HMAC-SHA256 timestamp verification and event deduplication.
- [x] FastAPI cash-out and provider webhook endpoints.
- [x] Automated settlement and security tests.
- [ ] PostgreSQL production database migration.
- [ ] External provider adapter integration.
- [ ] Settlement reconciliation.
- [ ] Advanced security testing.
- [ ] Audit logging and observability.
- [ ] Role-based access control.
- [ ] Document scanning and retention.

---

## ☕ Support the Project

If this project has helped your research, learning, or security operations, consider supporting its continued development.

<div align="center">

<a href="https://www.paypal.com/paypalme/bungtempong99">
<img src="https://img.shields.io/badge/☕-Support_Development-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=000000">
</a>

</div>

Your support helps sustain development, improve documentation,
maintain existing projects, build new tools, and dedicate more time
to open-source work.

---

<div align="center">

### BUILD · SECURE · ANALYZE · INNOVATE

**KONGALI1720 — Open Source Ecosystem**

</div>
