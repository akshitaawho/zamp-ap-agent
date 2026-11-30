import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional
from pydantic import BaseModel, Field
from stage2_extract import ExtractedInvoice


class MatchResult(BaseModel):
    is_semantic_duplicate: bool = False
    duplicate_run_id: Optional[str] = None
    duplicate_reason: Optional[str] = None

    po_found: bool = False
    match_method: str = "NONE"  # "EXACT_PO", "VENDOR_AMOUNT_FALLBACK", or "NONE"
    matched_po: Optional[dict] = None
    po_status: Optional[str] = None

    vendor_match_score: float = 0.0
    vendor_verified: bool = False
    match_flags: list[str] = Field(default_factory=list)


def get_po_total(po: dict) -> float:
    for key in (
        "total_amount",
        "po_total",
        "po_total_amount",
        "authorized_total",
        "authorized_amount",
        "grand_total",
        "amount",
        "total",
    ):
        if key in po and po[key] is not None:
            return float(po[key])
    items = get_po_items(po)
    subtotal = 0.0
    for i in items:
        line_val = i.get("line_total") or i.get("total") or i.get("amount")
        if line_val is None:
            qty = float(i.get("quantity", i.get("qty", 0)))
            price = float(i.get("unit_price", i.get("price", 0)))
            line_val = qty * price
        subtotal += float(line_val)
    tax = float(po.get("tax_amount", po.get("tax", 0.0)))
    return round(subtotal + tax, 2)


def get_po_items(po: dict) -> list[dict]:
    for key in ("line_items", "items", "authorized_items", "lines"):
        if key in po and isinstance(po[key], list):
            return po[key]
    return []


def _normalize_text(text: Optional[str]) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", "", text.lower())
    for suffix in ["inc", "ltd", "llc", "corp", "co", "services", "supply"]:
        cleaned = re.sub(rf"\b{suffix}\b", "", cleaned)
    return " ".join(cleaned.split())


def _normalize_id(identifier: Optional[str]) -> str:
    if not identifier:
        return ""
    return re.sub(r"[^A-Z0-9]", "", identifier.upper())


def _vendor_similarity(inv_vendor: str, erp_vendor: str) -> float:
    a = _normalize_text(inv_vendor)
    b = _normalize_text(erp_vendor)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return round(SequenceMatcher(None, a, b).ratio(), 3)


def run_stage3_match(
    invoice: ExtractedInvoice,
    po_path: str = "data/purchase_orders.json",
    history_path: str = "data/run_history.json",
) -> tuple[Optional[MatchResult], Optional[str]]:
    result = MatchResult()

    # 1. Semantic Duplicate Detection against Run History
    hist_file = Path(history_path)
    if hist_file.exists():
        try:
            with open(hist_file, "r") as f:
                history = json.load(f)

            inv_num_norm = _normalize_id(invoice.invoice_number)
            for record in history:
                rec_inv_norm = _normalize_id(record.get("invoice_number"))
                rec_total = float(record.get("total_amount", 0.0))
                vendor_sim = _vendor_similarity(invoice.vendor_name, record.get("vendor_name", ""))

                same_inv_num = bool(inv_num_norm and inv_num_norm == rec_inv_norm)
                same_amount = abs(invoice.total_amount - rec_total) <= 0.01

                if same_inv_num and vendor_sim >= 0.80 and same_amount:
                    result.is_semantic_duplicate = True
                    result.duplicate_run_id = record.get("run_id")
                    result.duplicate_reason = (
                        f"Matches prior paid invoice {record.get('invoice_number')} "
                        f"({record.get('vendor_name')}, ${rec_total:,.2f}) from {record.get('run_id')}"
                    )
                    result.match_flags.append(f"SEMANTIC_DUPLICATE ({record.get('run_id')})")
                    break
        except Exception as e:
            return None, f"Failed to read run history: {e}"

    # 2. Load ERP Purchase Orders
    po_file = Path(po_path)
    if not po_file.exists():
        return None, f"ERP Purchase Order ledger not found at {po_path}"

    try:
        with open(po_file, "r") as f:
            purchase_orders = json.load(f)
    except Exception as e:
        return None, f"Failed to parse purchase orders: {e}"

    # 3. Primary Lookup: Exact PO Number Match
    matched_po = None
    inv_po_norm = _normalize_id(invoice.po_number)

    if inv_po_norm:
        for po in purchase_orders:
            if _normalize_id(po.get("po_number")) == inv_po_norm:
                matched_po = po
                result.match_method = "EXACT_PO"
                break

    # 4. Fallback Lookup: Vendor + Total Amount Inference when PO is missing on invoice
    if matched_po is None:
        best_candidate = None
        best_score = 0.0
        for po in purchase_orders:
            sim = _vendor_similarity(invoice.vendor_name, po.get("vendor_name", ""))
            po_total = get_po_total(po)
            amount_match = abs(invoice.total_amount - po_total) <= 0.01
            if sim >= 0.80 and amount_match and sim > best_score:
                best_candidate = po
                best_score = sim

        if best_candidate is not None:
            matched_po = best_candidate
            result.match_method = "VENDOR_AMOUNT_FALLBACK"
            result.match_flags.append(
                f"PO missing on invoice — inferred {matched_po.get('po_number')} via vendor & total match"
            )

    # 5. Populate PO & Vendor Verification Telemetry
    if matched_po is None:
        result.po_found = False
        if not invoice.po_number:
            result.match_flags.append("MISSING_PO_REFERENCE")
        else:
            result.match_flags.append(f"PO_NOT_FOUND ({invoice.po_number})")
        return result, None

    result.po_found = True
    result.matched_po = matched_po
    result.po_status = matched_po.get("status", "UNKNOWN")

    sim_score = _vendor_similarity(invoice.vendor_name, matched_po.get("vendor_name", ""))
    result.vendor_match_score = sim_score
    result.vendor_verified = sim_score >= 0.80

    if not result.vendor_verified:
        result.match_flags.append(
            f"VENDOR_MISMATCH (Invoice: '{invoice.vendor_name}' vs PO: '{matched_po.get('vendor_name')}')"
        )

    if result.po_status != "OPEN":
        result.match_flags.append(f"PO_ALREADY_{result.po_status} ({matched_po.get('po_number')})")

    return result, None