import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional
from pydantic import BaseModel, Field
from stage2_extract import ExtractedInvoice


class POLineItem(BaseModel):
    description: str
    quantity: float
    billed_qty: float = 0.0
    unit_price: float
    line_total: float


class PurchaseOrder(BaseModel):
    po_number: str
    vendor_name: str
    currency: str = "USD"
    status: str = "OPEN"
    match_type: str = "2_WAY"
    subtotal: float
    tax_amount: float = 0.0
    total_amount: float
    invoiced_amount: float = 0.0
    line_items: list[POLineItem] = Field(default_factory=list)


class GRNItem(BaseModel):
    description: str
    received_qty: float


class GoodsReceipt(BaseModel):
    grn_number: str
    po_number: str
    received_date: str
    warehouse_location: str
    items: list[GRNItem] = Field(default_factory=list)


class VendorRecord(BaseModel):
    vendor_id: str
    legal_name: str
    aliases: list[str] = Field(default_factory=list)
    verified_currency: str = "USD"
    verified_iban: Optional[str] = None
    verified_swift: Optional[str] = None
    status: str = "ACTIVE"


class MatchResult(BaseModel):
    is_semantic_duplicate: bool = False
    duplicate_run_id: Optional[str] = None
    duplicate_reason: Optional[str] = None

    po_found: bool = False
    match_method: str = "NONE"
    matched_po: Optional[PurchaseOrder] = None
    po_status: Optional[str] = None
    goods_receipts: list[GoodsReceipt] = Field(default_factory=list)
    vendor_record: Optional[VendorRecord] = None

    vendor_match_score: float = 0.0
    vendor_verified: bool = False
    match_flags: list[str] = Field(default_factory=list)


def _normalize_text(text: Optional[str]) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", "", text.lower())
    for suffix in ["inc", "ltd", "llc", "corp", "co", "services", "supply", "gmbh"]:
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
    grn_path: str = "data/goods_receipts.json",
    vendor_path: str = "data/vendor_master.json",
    history_path: str = "data/run_history.json",
) -> tuple[Optional[MatchResult], Optional[str]]:
    result = MatchResult()

    # 1. Semantic Duplicate Detection against Run History
    hist_file = Path(history_path)
    if hist_file.exists():
        try:
            history = json.loads(hist_file.read_text())
            inv_num_norm = _normalize_id(invoice.invoice_number)
            for record in history:
                rec_inv_norm = _normalize_id(record.get("invoice_number"))
                rec_total = float(record.get("total_amount", 0.0))
                vendor_sim = _vendor_similarity(invoice.vendor_name, record.get("vendor_name", ""))

                if (
                    inv_num_norm
                    and inv_num_norm == rec_inv_norm
                    and vendor_sim >= 0.80
                    and abs(invoice.total_amount - rec_total) <= 0.01
                ):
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

    # 2. Vendor Master Lookup (Legal Name + Approved Aliases)
    vnd_file = Path(vendor_path)
    if vnd_file.exists():
        try:
            raw_vendors = json.loads(vnd_file.read_text())
            vendors = [VendorRecord.model_validate(v) for v in raw_vendors]
            best_vnd: Optional[VendorRecord] = None
            best_vnd_score = 0.0
            for v in vendors:
                candidates = [v.legal_name] + v.aliases
                score = max(_vendor_similarity(invoice.vendor_name, c) for c in candidates)
                if score >= 0.80 and score > best_vnd_score:
                    best_vnd = v
                    best_vnd_score = score
            result.vendor_record = best_vnd
        except Exception as e:
            return None, f"Failed to validate vendor master schema: {e}"

    # 3. Load & Validate Canonical ERP Purchase Orders
    po_file = Path(po_path)
    if not po_file.exists():
        return None, f"ERP Purchase Order ledger not found at {po_path}"

    try:
        raw_pos = json.loads(po_file.read_text())
        purchase_orders = [PurchaseOrder.model_validate(item) for item in raw_pos]
    except Exception as e:
        return None, f"Failed to validate ERP purchase orders schema: {e}"

    # 4. Primary Lookup: Exact PO Number Match
    matched_po: Optional[PurchaseOrder] = None
    inv_po_norm = _normalize_id(invoice.po_number)

    if inv_po_norm:
        for po in purchase_orders:
            if _normalize_id(po.po_number) == inv_po_norm:
                matched_po = po
                result.match_method = "EXACT_PO"
                break

    # 5. Fallback Lookup: Vendor + Total Amount Inference when PO is missing
    if matched_po is None:
        best_candidate: Optional[PurchaseOrder] = None
        best_score = 0.0
        for po in purchase_orders:
            sim = _vendor_similarity(invoice.vendor_name, po.vendor_name)
            if sim >= 0.80 and abs(invoice.total_amount - po.total_amount) <= 0.01 and sim > best_score:
                best_candidate = po
                best_score = sim

        if best_candidate is not None:
            matched_po = best_candidate
            result.match_method = "VENDOR_AMOUNT_FALLBACK"
            result.match_flags.append(
                f"PO missing on invoice — inferred {matched_po.po_number} via vendor & total match"
            )

    if matched_po is None:
        result.po_found = False
        result.match_flags.append("MISSING_PO_REFERENCE" if not invoice.po_number else f"PO_NOT_FOUND ({invoice.po_number})")
        return result, None

    result.po_found = True
    result.matched_po = matched_po
    result.po_status = matched_po.status

    # 6. Load Warehouse Goods Receipt Notes (GRN) for 3-Way Match
    grn_file = Path(grn_path)
    if grn_file.exists():
        try:
            raw_grns = json.loads(grn_file.read_text())
            all_grns = [GoodsReceipt.model_validate(g) for g in raw_grns]
            result.goods_receipts = [
                g for g in all_grns if _normalize_id(g.po_number) == _normalize_id(matched_po.po_number)
            ]
        except Exception as e:
            return None, f"Failed to validate goods receipts schema: {e}"

    sim_score = _vendor_similarity(invoice.vendor_name, matched_po.vendor_name)
    if result.vendor_record and _normalize_text(result.vendor_record.legal_name) == _normalize_text(matched_po.vendor_name):
        sim_score = max(sim_score, 0.95)

    result.vendor_match_score = sim_score
    result.vendor_verified = sim_score >= 0.80

    if not result.vendor_verified:
        result.match_flags.append(
            f"VENDOR_MISMATCH (Invoice: '{invoice.vendor_name}' vs PO: '{matched_po.vendor_name}')"
        )

    if result.po_status != "OPEN":
        result.match_flags.append(f"PO_ALREADY_{result.po_status} ({matched_po.po_number})")

    return result, None