# Autonomous Accounts Payable (AP) & Invoice Audit Workbench

An enterprise-grade, stateful Accounts Payable (AP) automation engine designed around **neuro-symbolic financial controls**: multimodal document perception (`Gemini 2.5 Flash`) paired with deterministic ERP cross-referencing, **2-Way & 3-Way Warehouse Receiving (GRN) matching**, **Vendor Master IBAN verification**, **FX policy governance**, and **human-in-the-loop exception routing**.

---

## Executive Overview

Standard LLM invoice parsers extract text, but fail in production finance because they lack stateful ERP memory, hallucinate arithmetic checks, and miss subtle fraud vectors. This workbench decouples **probabilistic document perception** from **deterministic financial enforcement** across a 5-stage pipeline:

1. **Stage 1 — Ingestion & Structural Triage (`stage1_intake.py`)**: Computes SHA-256 binary fingerprints for instant duplicate blocking, inspects PDF page density via `PyMuPDF`, and automatically routes native-text PDFs vs. low-density scanned images to Vision OCR.
2. **Stage 2 — Multimodal Structured Extraction (`stage2_extract.py`)**: Uses `Gemini 2.5 Flash` with strict `Pydantic` schema enforcement (`temperature=0.0`) to extract header metadata, line-item tables, remittance/IBAN details, and model confidence scores.
3. **Stage 3 — ERP PO, GRN & Vendor Master Matching (`stage3_match.py`)**: Performs semantic deduplication against historical ledger runs, resolves legal names and aliases against `data/vendor_master.json`, matches Purchase Orders (`EXACT_PO` with `VENDOR_AMOUNT_FALLBACK`), and loads Warehouse Goods Receipt Notes (`data/goods_receipts.json`) for physical goods.
4. **Stage 4 — Deterministic Policy, FX & Fraud Audit (`stage4_validate.py`)**: Enforces zero-LLM arithmetic verification, currency parity (`USD`/`EUR`/`GBP`/`INR`), $+2.0\%$ cumulative PO open-balance tolerances, 3-Way GRN quantity checks, Credit Memo (`< $0`) classification, and exact IBAN comparison against the Vendor Master to block Business Email Compromise (BEC) attacks.
5. **Stage 5 — Autonomous Routing & Self-Healing Loops (`stage5_decision.py`)**: Executes deterministic disposition (`AUTO-APPROVED`, `HOLD FOR REVIEW`, or `REJECTED`), drafts contextual vendor resolution emails for held invoices, commits stateful PO drawdown (`invoiced_amount` / `billed_qty` updates and automatic `OPEN -> CLOSED` transitions), and updates `vendor_master.json` when an analyst approves an override.

---

## System Architecture

```text
  [ Vendor Invoice PDF ]
            │
            ▼
┌────────────────────────────────────────────────────────┐
│ Stage 1: Ingestion & Structural Triage                 │
│ • SHA-256 binary deduplication  • Native vs. OCR mode  │
└────────────────────────────────────────────────────────┘
            │
            ▼
┌────────────────────────────────────────────────────────┐
│ Stage 2: Multimodal Perception (Gemini 2.5 Flash)      │
│ • Strict Pydantic schema  • Remittance & IBAN parsing  │
└────────────────────────────────────────────────────────┘
            │
            ▼
┌────────────────────────────────────────────────────────┐
│ Stage 3: Stateful ERP Cross-Reference                  │
│ • purchase_orders.json  • goods_receipts.json (GRN)    │
│ • vendor_master.json    • run_history.json (Semantic)  │
└────────────────────────────────────────────────────────┘
            │
            ▼
┌────────────────────────────────────────────────────────┐
│ Stage 4: Deterministic Financial & Fraud Controls      │
│ • Arithmetic & FX check • +2.0% PO drawdown tolerance  │
│ • 3-Way GRN qty audit   • Vendor Master IBAN BEC guard │
└────────────────────────────────────────────────────────┘
            │
            ▼
┌────────────────────────────────────────────────────────┐
│ Stage 5: Disposition, Ledger Commit & Self-Healing     │
│ • AUTO-APPROVED ──► Commits PO drawdown & closes PO    │
│ • HOLD / REJECT ──► Routes queue & drafts vendor email │
│ • Analyst Override ─► Self-heals Vendor Master aliases │
└────────────────────────────────────────────────────────┘
```

---

## Benchmark Scenarios & Regression Coverage

The repository includes 5 synthetic benchmark PDFs (`sample_invoices/`) and an **8-test automated `pytest` suite** (`tests/test_pipeline.py`) covering production edge cases:

| Case | Scenario | Control Triggered | Disposition | Routing Queue |
| :--- | :--- | :--- | :--- | :--- |
| **Case 01** | `1_happy_path_apex_cloud.pdf` | Exact 2-Way PO match (`PO-2026-101`), valid arithmetic & currency | `AUTO-APPROVED` | ERP Payment Scheduled (Net 30) |
| **Case 02** | `2_partial_delivery_northstar.pdf` | 3-Way GRN shortfall (`60` units billed vs. `45` confirmed on `GRN-2026-801`) | `HOLD FOR REVIEW` | 3-Way Receiving / Warehouse Discrepancy |
| **Case 03** | `3_hidden_surcharge_metro.pdf` | Unauthorized `$85.00` fuel surcharge (`+6.56% > +2.0%` tolerance) | `HOLD FOR REVIEW` | AP Exception & Buyer Approval |
| **Case 04** | `4_scanned_duplicate_summit.pdf` | Vision OCR + SHA-256 / semantic match against paid `INV-SOS-3391` | `REJECTED` | Duplicate Prevention Block |
| **Case 05** | `5_currency_remittance_fraud.pdf` | Unverified IBAN change (`BEC` alert) + `EUR` billed on `USD` PO | `HOLD FOR REVIEW` | Treasury & Fraud Compliance Hold |
| **Test 06** | Silent IBAN Swap (Unit Test) | IBAN mismatch against `vendor_master.json` with no warning banner | `HOLD FOR REVIEW` | Treasury & Fraud Compliance Hold |
| **Test 07** | Vendor Credit Memo (Unit Test) | Negative invoice total (`-$85.00`) classified as Credit Memo | `HOLD FOR REVIEW` | AR / AP Credit Offset Reconciliation |
| **Test 08** | Stateful PO Drawdown (Unit Test) | Cumulative billing reaches `100%` of PO total; auto-closes PO | `CLOSED` | ERP Ledger State Committed |

---

## Repository Structure

```text
zamp-ap-agent/
├── app.py                     # Full-bleed Streamlit Workbench & Audit Ledger / ERP Master UI
├── stage1_intake.py           # Binary hashing, PDF density inspection & OCR routing
├── stage2_extract.py          # Gemini 2.5 Flash structured extraction & Pydantic models
├── stage3_match.py            # ERP PO, Warehouse GRN, Vendor Master & semantic duplicate matching
├── stage4_validate.py         # Deterministic arithmetic, FX, 3-Way GRN, Credit Memo & BEC checks
├── stage5_decision.py         # Disposition engine, vendor email drafting, PO drawdown & self-healing
├── data/
│   ├── purchase_orders.json   # Canonical ERP Purchase Orders (2-Way/3-Way & drawdown state)
│   ├── goods_receipts.json    # Warehouse Goods Receipt Notes (GRNs) for 3-Way matching
│   ├── vendor_master.json     # Verified Vendor Master (legal names, aliases, IBAN/SWIFT)
│   └── run_history.json       # Immutable audit log & duplicate prevention ledger
├── sample_invoices/           # 5 realistic PDF invoices (native text & rotated scanned JPEG-PDF)
├── scripts/
│   └── generate_samples.py    # Deterministic generator for ERP ledgers & sample invoice PDFs
├── tests/
│   └── test_pipeline.py       # 8-case pytest regression suite
└── requirements.txt           # Python dependencies
```

---

## Quickstart & Local Setup

### 1. Install Dependencies
```bash
git clone [https://github.com/](https://github.com/)<your-username>/zamp-ap-agent.git
cd zamp-ap-agent
pip install -r requirements.txt
```

### 2. Configure API Key
Create a `.env` file in the project root:
```env
GEMINI_API_KEY=your_google_gemini_api_key
```

### 3. Run the Automated Regression Suite
```bash
python -m pytest -v
```

### 4. Launch the AP Workbench
```bash
python -m streamlit run app.py
```

*(Optional)* To reset the ERP ledgers (`purchase_orders.json`, `goods_receipts.json`, `vendor_master.json`) and regenerate all 5 sample PDFs cleanly:
```bash
python scripts/generate_samples.py
```