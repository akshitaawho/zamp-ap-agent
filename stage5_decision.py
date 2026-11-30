import json
from pathlib import Path
from typing import Optional
from pydantic import BaseModel, Field
from stage1_intake import IngestionPacket
from stage2_extract import ExtractedInvoice
from stage3_match import MatchResult
from stage4_validate import ValidationResult


class FinalDecision(BaseModel):
    status: str  # "AUTO-APPROVED", "HOLD FOR REVIEW", or "REJECTED"
    routing_queue: str
    decision_reason: str
    triggered_rules: list[str] = Field(default_factory=list)


def run_stage5_decision(
    packet: IngestionPacket,
    invoice: ExtractedInvoice,
    match: MatchResult,
    validation: ValidationResult,
) -> FinalDecision:
    """
    Deterministic AP decision engine:
    - REJECTED: Binary/semantic duplicates, closed POs, arithmetic errors, or vendor mismatches.
    - HOLD FOR REVIEW: Over-tolerance variances (>2%), unauthorized surcharges, partial deliveries, missing POs, or low OCR confidence.
    - AUTO-APPROVED: Clean 2-way match on an OPEN PO within <=2% tolerance and >=85% OCR confidence.
    """
    # Priority 1: Hard Rejections (Fraud / Duplicate / Closed PO / Vendor Mismatch)
    if packet.is_exact_duplicate:
        return FinalDecision(
            status="REJECTED",
            routing_queue="Duplicate Prevention Block",
            decision_reason=f"Exact binary file duplicate of {packet.duplicate_run_id}. Blocked prior to payment.",
            triggered_rules=["BINARY_DUPLICATE"],
        )

    if match.is_semantic_duplicate:
        return FinalDecision(
            status="REJECTED",
            routing_queue="Duplicate Prevention Block",
            decision_reason=match.duplicate_reason or f"Semantic duplicate of {match.duplicate_run_id}.",
            triggered_rules=match.match_flags,
        )

    if match.po_found and match.po_status == "CLOSED":
        return FinalDecision(
            status="REJECTED",
            routing_queue="Vendor Dispute / Closed PO",
            decision_reason=f"Referenced PO {match.matched_po.get('po_number')} is already CLOSED in ERP.",
            triggered_rules=match.match_flags,
        )

    if match.po_found and not match.vendor_verified:
        return FinalDecision(
            status="REJECTED",
            routing_queue="Vendor Master Compliance",
            decision_reason="Billing vendor does not match authorized vendor on ERP Purchase Order.",
            triggered_rules=match.match_flags,
        )

    if not validation.math_valid:
        return FinalDecision(
            status="REJECTED",
            routing_queue="Vendor Billing Correction",
            decision_reason="Invoice line items and tax do not sum to the stated total amount.",
            triggered_rules=validation.validation_flags,
        )

    # Priority 2: Human-in-the-Loop Exceptions (Hold for Review)
    if not match.po_found:
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="Procurement / Non-PO Coding",
            decision_reason="No matching Purchase Order found in ERP. Requires cost-center owner approval.",
            triggered_rules=match.match_flags + validation.validation_flags,
        )

    if not validation.within_tolerance or validation.unmatched_line_items:
        reasons = []
        if not validation.within_tolerance:
            reasons.append(f"exceeds 2.0% tolerance (+{validation.variance_pct:.2f}%)")
        if validation.unmatched_line_items:
            reasons.append("contains unauthorized line-item charges")
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="AP Exception & Buyer Approval",
            decision_reason=f"Invoice {' and '.join(reasons)}. Routed to buyer for variance sign-off.",
            triggered_rules=validation.validation_flags,
        )

    if validation.is_partial_delivery:
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="Receiving / Partial Shipment Queue",
            decision_reason=(
                f"Partial delivery billed (${invoice.total_amount:,.2f} of ${validation.po_total:,.2f} PO). "
                "Hold for warehouse GRN confirmation; keep PO OPEN."
            ),
            triggered_rules=validation.validation_flags,
        )

    if invoice.confidence_score < 0.85:
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="OCR Quality Verification",
            decision_reason=f"Extraction confidence ({int(invoice.confidence_score * 100)}%) is below 85% auto-approval floor.",
            triggered_rules=validation.validation_flags,
        )

    # Priority 3: Straight-Through Processing (Auto-Approved)
    po_num = match.matched_po.get("po_number")
    return FinalDecision(
        status="AUTO-APPROVED",
        routing_queue="ERP Payment Scheduled (Net 30)",
        decision_reason=(
            f"Exact 2-way match against {po_num} within +2.0% policy tolerance "
            f"(variance ${validation.variance_amount:+,.2f}). Cleared for straight-through payment."
        ),
        triggered_rules=["2_WAY_MATCH_PASS", "WITHIN_TOLERANCE", "HIGH_OCR_CONFIDENCE"],
    )


def log_run_to_history(
    packet: IngestionPacket,
    invoice: ExtractedInvoice,
    decision: FinalDecision,
    override_by: Optional[str] = None,
    history_path: str = "data/run_history.json",
) -> None:
    """Appends or updates an immutable audit record in data/run_history.json."""
    path = Path(history_path)
    history = []
    if path.exists():
        try:
            with open(path, "r") as f:
                history = json.load(f)
        except Exception:
            history = []

    record = {
        "run_id": packet.run_id,
        "timestamp": packet.timestamp,
        "filename": packet.filename,
        "sha256_hash": packet.sha256_hash,
        "vendor_name": invoice.vendor_name,
        "invoice_number": invoice.invoice_number,
        "po_number": invoice.po_number,
        "total_amount": invoice.total_amount,
        "status": decision.status,
        "decision_reason": decision.decision_reason,
    }
    if override_by:
        record["human_override"] = override_by

    # Avoid duplicating the same run_id if user clicks action buttons multiple times
    history = [r for r in history if r.get("run_id") != packet.run_id]
    history.append(record)

    with open(path, "w") as f:
        json.dump(history, f, indent=2)