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
    vendor_email_draft: Optional[str] = None


def _build_vendor_draft(invoice: ExtractedInvoice, po_num: Optional[str], issue_summary: str, action_required: str) -> str:
    po_ref = po_num or "N/A"
    return (
        f"Subject: Action Required: Invoice {invoice.invoice_number} (PO: {po_ref}) — Payment Hold Notice\n\n"
        f"Dear {invoice.vendor_name} Billing Team,\n\n"
        f"We have completed automated intake and 2-way verification for Invoice {invoice.invoice_number} "
        f"({invoice.currency} {invoice.total_amount:,.2f}). Payment is currently paused due to the following policy exception:\n\n"
        f"• Finding: {issue_summary}\n"
        f"• Required Next Step: {action_required}\n\n"
        f"Please reply directly with the updated documentation so we can release this invoice for Net 30 settlement.\n\n"
        f"Best regards,\n"
        f"Accounts Payable Operations"
    )


def run_stage5_decision(
    packet: IngestionPacket,
    invoice: ExtractedInvoice,
    match: MatchResult,
    validation: ValidationResult,
) -> FinalDecision:
    po_num = match.matched_po.get("po_number") if match.matched_po else invoice.po_number

    # Priority 1: Hard Rejections (Fraud / Duplicate / Closed PO / Currency Mismatch / Vendor Mismatch)
    if packet.is_exact_duplicate:
        return FinalDecision(
            status="REJECTED",
            routing_queue="Duplicate Prevention Block",
            decision_reason=f"Exact binary file duplicate of {packet.duplicate_run_id}. Blocked prior to payment.",
            triggered_rules=["BINARY_DUPLICATE"],
        )

    if match.is_semantic_duplicate:
        reason = match.duplicate_reason or f"Semantic duplicate of {match.duplicate_run_id}."
        return FinalDecision(
            status="REJECTED",
            routing_queue="Duplicate Prevention Block",
            decision_reason=reason,
            triggered_rules=match.match_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                po_num,
                f"Duplicate submission detected ({reason}).",
                "No action needed if submitted in error; otherwise provide a distinct invoice reference.",
            ),
        )

    if not validation.remittance_safe:
        reason = (
            f"Unverified bank/remittance change requested on invoice ({invoice.remittance_bank_info or 'new account details'}). "
            "Blocked under Business Email Compromise (BEC) fraud controls."
        )
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="Treasury & Fraud Compliance Hold",
            decision_reason=reason,
            triggered_rules=validation.validation_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                po_num,
                "Invoice contains updated remittance/bank instructions not verified in our Vendor Master.",
                "Complete our out-of-band Treasury bank verification call before funds can be disbursed.",
            ),
        )

    if not validation.currency_valid:
        reason = (
            f"Currency mismatch: Invoice billed in {validation.invoice_currency} "
            f"against {validation.po_currency}-denominated PO {po_num}."
        )
        return FinalDecision(
            status="REJECTED",
            routing_queue="FX / Currency Billing Correction",
            decision_reason=reason,
            triggered_rules=validation.validation_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                po_num,
                reason,
                f"Re-issue Invoice {invoice.invoice_number} in {validation.po_currency} to match the governing Purchase Order.",
            ),
        )

    if match.po_found and match.po_status == "CLOSED":
        reason = f"Referenced PO {po_num} is already CLOSED in ERP."
        return FinalDecision(
            status="REJECTED",
            routing_queue="Vendor Dispute / Closed PO",
            decision_reason=reason,
            triggered_rules=match.match_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                po_num,
                reason,
                "Confirm the active OPEN Purchase Order number with your Zamp procurement contact.",
            ),
        )

    if match.po_found and not match.vendor_verified:
        return FinalDecision(
            status="REJECTED",
            routing_queue="Vendor Master Compliance",
            decision_reason="Billing vendor does not match authorized vendor on ERP Purchase Order.",
            triggered_rules=match.match_flags,
        )

    if not validation.math_valid:
        reason = "Invoice line items and tax do not sum to the stated total amount."
        return FinalDecision(
            status="REJECTED",
            routing_queue="Vendor Billing Correction",
            decision_reason=reason,
            triggered_rules=validation.validation_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                po_num,
                reason,
                "Submit a corrected invoice with reconciled line-item and tax totals.",
            ),
        )

    # Priority 2: Human-in-the-Loop Exceptions (Hold for Review)
    if not match.po_found:
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="Procurement / Non-PO Coding",
            decision_reason="No matching Purchase Order found in ERP. Requires cost-center owner approval.",
            triggered_rules=match.match_flags + validation.validation_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                None,
                "No valid Purchase Order reference was found on the invoice.",
                "Provide the authorized Zamp PO number so we can complete 2-way matching.",
            ),
        )

    if not validation.within_tolerance or validation.unmatched_line_items:
        reasons = []
        if not validation.within_tolerance:
            reasons.append(f"exceeds 2.0% tolerance (+{validation.variance_pct:.2f}%)")
        if validation.unmatched_line_items:
            reasons.append("contains unauthorized line-item charges")
        summary = f"Invoice {' and '.join(reasons)}."
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="AP Exception & Buyer Approval",
            decision_reason=f"{summary} Routed to buyer for variance sign-off.",
            triggered_rules=validation.validation_flags,
            vendor_email_draft=_build_vendor_draft(
                invoice,
                po_num,
                f"{summary} ({'; '.join(validation.unmatched_line_items)})",
                "Issue a revised invoice removing unapproved charges or submit a Credit Memo for the variance.",
            ),
        )

    if validation.is_partial_delivery or "PARTIAL_QUANTITY_BILLED" in validation.validation_flags:
        return FinalDecision(
            status="HOLD FOR REVIEW",
            routing_queue="Receiving / Partial Shipment Queue",
            decision_reason=(
                f"Partial delivery billed ({validation.invoice_currency} {invoice.total_amount:,.2f} of "
                f"{validation.po_currency} {validation.po_total:,.2f} PO). Hold for warehouse GRN confirmation; keep PO OPEN."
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
    return FinalDecision(
        status="AUTO-APPROVED",
        routing_queue="ERP Payment Scheduled (Net 30)",
        decision_reason=(
            f"Exact 2-way match against {po_num} ({validation.po_currency}) within +2.0% policy tolerance "
            f"(variance {validation.invoice_currency} {validation.variance_amount:+,.2f}). Cleared for straight-through payment."
        ),
        triggered_rules=["2_WAY_MATCH_PASS", "CURRENCY_MATCH", "REMITTANCE_VERIFIED"],
    )


def log_run_to_history(
    packet: IngestionPacket,
    invoice: ExtractedInvoice,
    decision: FinalDecision,
    override_by: Optional[str] = None,
    history_path: str = "data/run_history.json",
) -> None:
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
        "currency": invoice.currency,
        "total_amount": invoice.total_amount,
        "status": decision.status,
        "decision_reason": decision.decision_reason,
    }
    if override_by:
        record["human_override"] = override_by

    history = [r for r in history if r.get("run_id") != packet.run_id]
    history.append(record)

    with open(path, "w") as f:
        json.dump(history, f, indent=2)