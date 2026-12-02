import sys
from pathlib import Path

# Ensure project root is importable when running pytest
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stage1_intake import IngestionPacket
from stage2_extract import ExtractedInvoice, LineItem
from stage3_match import run_stage3_match
from stage4_validate import run_stage4_validate
from stage5_decision import run_stage5_decision


def _dummy_packet(filename: str = "test.pdf", sha: str = "abc123") -> IngestionPacket:
    return IngestionPacket(
        run_id="RUN-TEST-001",
        timestamp="2026-12-02T12:00:00Z",
        filename=filename,
        file_size_kb=2.0,
        page_count=1,
        sha256_hash=sha,
        doc_mode="NATIVE_TEXT",
        extracted_char_count=400,
        warnings=[],
        is_exact_duplicate=False,
        duplicate_run_id=None,
        raw_bytes=b"%PDF-1.4 dummy",
    )


def test_case01_happy_path_auto_approved():
    inv = ExtractedInvoice(
        vendor_name="Apex Cloud Services Inc.",
        invoice_number="INV-AC-9041",
        po_number="PO-2026-101",
        currency="USD",
        line_items=[
            LineItem(description="Dedicated GPU Compute Cluster (Monthly)", quantity=2, unit_price=1800.0, line_total=3600.0),
            LineItem(description="Enterprise S3 Backup Storage (10TB)", quantity=1, unit_price=500.0, line_total=500.0),
        ],
        subtotal=4100.0,
        tax_amount=410.0,
        total_amount=4510.0,
        confidence_score=0.99,
    )
    match_res, err = run_stage3_match(inv)
    assert err is None and match_res is not None
    val_res, err = run_stage4_validate(inv, match_res)
    assert err is None and val_res is not None
    decision = run_stage5_decision(_dummy_packet(), inv, match_res, val_res)
    assert decision.status == "AUTO-APPROVED"


def test_case02_partial_delivery_held():
    inv = ExtractedInvoice(
        vendor_name="Northstar Logistics Corp",
        invoice_number="NS-2026-4410",
        po_number="PO-2026-104",
        currency="USD",
        line_items=[
            LineItem(description="Heavy-Duty Pallet Crates (Model X4)", quantity=60, unit_price=50.0, line_total=3000.0),
        ],
        subtotal=3000.0,
        tax_amount=0.0,
        total_amount=3000.0,
        confidence_score=0.98,
    )
    match_res, _ = run_stage3_match(inv)
    val_res, _ = run_stage4_validate(inv, match_res)
    decision = run_stage5_decision(_dummy_packet(), inv, match_res, val_res)
    assert val_res.is_partial_delivery is True
    assert decision.status == "HOLD FOR REVIEW"


def test_case03_hidden_surcharge_held_with_draft():
    inv = ExtractedInvoice(
        vendor_name="Metro Packaging Co.",
        invoice_number="MP-7782",
        po_number="PO-2026-108",
        currency="USD",
        line_items=[
            LineItem(description="Custom Branded Shipping Boxes (Bundle of 500)", quantity=4, unit_price=250.0, line_total=1000.0),
            LineItem(description="Biodegradable Void Fill Packing Peanuts", quantity=2, unit_price=100.0, line_total=200.0),
            LineItem(description="Expedited Regional Fuel & Handling Surcharge", quantity=1, unit_price=85.0, line_total=85.0),
        ],
        subtotal=1285.0,
        tax_amount=96.0,
        total_amount=1381.0,
        confidence_score=0.98,
    )
    match_res, _ = run_stage3_match(inv)
    val_res, _ = run_stage4_validate(inv, match_res)
    decision = run_stage5_decision(_dummy_packet(), inv, match_res, val_res)
    assert val_res.within_tolerance is False
    assert decision.status == "HOLD FOR REVIEW"
    assert decision.vendor_email_draft is not None


def test_case04_semantic_duplicate_rejected():
    inv = ExtractedInvoice(
        vendor_name="SUMMIT OFFICE SUPPLY LTD",
        invoice_number="INV-SOS-3391",
        po_number=None,
        currency="USD",
        line_items=[
            LineItem(description="Ergonomic Mesh Task Chairs", quantity=5, unit_price=320.0, line_total=1600.0),
        ],
        subtotal=1600.0,
        tax_amount=128.0,
        total_amount=1728.0,
        confidence_score=0.95,
    )
    match_res, _ = run_stage3_match(inv)
    val_res, _ = run_stage4_validate(inv, match_res)
    decision = run_stage5_decision(_dummy_packet(), inv, match_res, val_res)
    assert match_res.is_semantic_duplicate is True
    assert decision.status == "REJECTED"


def test_case05_bec_bank_fraud_and_fx_mismatch_blocked():
    inv = ExtractedInvoice(
        vendor_name="Vanguard Cyber Defense GmbH",
        invoice_number="VCD-2026-889",
        po_number="PO-2026-115",
        currency="EUR",
        line_items=[
            LineItem(description="Zero-Trust Endpoint Security Licenses", quantity=10, unit_price=320.0, line_total=3200.0),
        ],
        subtotal=3200.0,
        tax_amount=0.0,
        total_amount=3200.0,
        remittance_bank_info="IBAN: DE89370400440532013000",
        bank_change_requested=True,
        confidence_score=0.99,
    )
    match_res, _ = run_stage3_match(inv)
    val_res, _ = run_stage4_validate(inv, match_res)
    decision = run_stage5_decision(_dummy_packet(), inv, match_res, val_res)
    assert val_res.remittance_safe is False
    assert decision.status == "HOLD FOR REVIEW"
    assert "Treasury" in decision.routing_queue