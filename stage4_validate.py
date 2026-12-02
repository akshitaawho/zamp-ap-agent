import re
from difflib import SequenceMatcher
from typing import Optional
from pydantic import BaseModel, Field
from stage2_extract import ExtractedInvoice
from stage3_match import MatchResult

TOLERANCE_PCT = 2.0


class PolicyCheck(BaseModel):
    rule_name: str
    passed: bool
    severity: str  # "PASS", "WARN", or "FAIL"
    detail: str


class ValidationResult(BaseModel):
    math_valid: bool = True
    currency_valid: bool = True
    remittance_safe: bool = True
    is_credit_memo: bool = False
    three_way_grn_valid: bool = True
    is_partial_delivery: bool = False
    within_tolerance: bool = True

    po_currency: str = "USD"
    invoice_currency: str = "USD"
    po_total: float = 0.0
    remaining_po_balance: float = 0.0
    invoice_total: float = 0.0
    variance_amount: float = 0.0
    variance_pct: float = 0.0

    unmatched_line_items: list[str] = Field(default_factory=list)
    checks: list[PolicyCheck] = Field(default_factory=list)
    validation_flags: list[str] = Field(default_factory=list)


def _desc_similarity(a: str, b: str) -> float:
    clean_a = re.sub(r"[^a-z0-9\s]", "", a.lower()).strip()
    clean_b = re.sub(r"[^a-z0-9\s]", "", b.lower()).strip()
    if not clean_a or not clean_b:
        return 0.0
    if clean_a in clean_b or clean_b in clean_a:
        return 0.95
    return SequenceMatcher(None, clean_a, clean_b).ratio()


def run_stage4_validate(
    invoice: ExtractedInvoice,
    match: MatchResult,
) -> tuple[Optional[ValidationResult], Optional[str]]:
    inv_curr = (invoice.currency or "USD").upper().strip()
    res = ValidationResult(invoice_total=invoice.total_amount, invoice_currency=inv_curr)

    # 0. Credit Memo Detection (Negative Total Amount)
    if invoice.total_amount < -0.01:
        res.is_credit_memo = True
        res.within_tolerance = True
        res.validation_flags.append("CREDIT_MEMO_DETECTED")
        res.checks.append(
            PolicyCheck(
                rule_name="Document Financial Classification",
                passed=True,
                severity="WARN",
                detail=f"Negative balance ({inv_curr} {invoice.total_amount:,.2f}) classified as Vendor Credit Memo.",
            )
        )
        return res, None

    
    # 1. Internal Invoice Arithmetic Audit
    line_sum = round(sum(item.line_total for item in invoice.line_items), 2)
    subtotal_ok = abs(line_sum - invoice.subtotal) <= 0.02
    grand_total_ok = abs(round(invoice.subtotal + invoice.tax_amount, 2) - invoice.total_amount) <= 0.02

    res.math_valid = subtotal_ok and grand_total_ok
    if res.math_valid:
        res.checks.append(
            PolicyCheck(
                rule_name="Invoice Arithmetic Integrity",
                passed=True,
                severity="PASS",
                detail=f"Line items ({inv_curr} {line_sum:,.2f}) + Tax ({invoice.tax_amount:,.2f}) = {inv_curr} {invoice.total_amount:,.2f}",
            )
        )
    else:
        res.validation_flags.append("ARITHMETIC_MISMATCH")
        res.checks.append(
            PolicyCheck(
                rule_name="Invoice Arithmetic Integrity",
                passed=False,
                severity="FAIL",
                detail=f"Line sum {line_sum:,.2f} + tax {invoice.tax_amount:,.2f} != total {invoice.total_amount:,.2f}",
            )
        )

    # 2. Remittance & Vendor Master IBAN Verification (BEC Protection)
    extracted_iban_match = re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", (invoice.remittance_bank_info or "").upper())
    extracted_iban = extracted_iban_match.group(0) if extracted_iban_match else None
    master_iban = (match.vendor_record.verified_iban or "").upper() if match.vendor_record else ""

    if extracted_iban and master_iban and extracted_iban != master_iban:
        res.remittance_safe = False
        res.validation_flags.append("IBAN_MISMATCH_BEC_ALERT")
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=False,
                severity="FAIL",
                detail=(
                    f"Invoice IBAN ({extracted_iban}) does not match Vendor Master verified IBAN "
                    f"({master_iban} for {match.vendor_record.vendor_id})."
                ),
            )
        )
    elif invoice.bank_change_requested:
        res.remittance_safe = False
        res.validation_flags.append("REMITTANCE_BANK_CHANGE_ALERT")
        bank_str = f" ({invoice.remittance_bank_info})" if invoice.remittance_bank_info else ""
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=False,
                severity="FAIL",
                detail=f"Unverified bank change requested{bank_str}. Requires out-of-band Treasury callback.",
            )
        )
    else:
        verified_note = (
            f"Matches Vendor Master ({match.vendor_record.vendor_id})"
            if (extracted_iban and master_iban and extracted_iban == master_iban)
            else "No unauthorized remittance or IBAN deviations detected."
        )
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=True,
                severity="PASS",
                detail=verified_note,
            )
        )# 2. Remittance & Vendor Master IBAN Verification (BEC Protection)
    extracted_iban_match = re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", (invoice.remittance_bank_info or "").upper())
    extracted_iban = extracted_iban_match.group(0) if extracted_iban_match else None
    master_iban = (match.vendor_record.verified_iban or "").upper() if match.vendor_record else ""

    if extracted_iban and master_iban and extracted_iban != master_iban:
        res.remittance_safe = False
        res.validation_flags.append("IBAN_MISMATCH_BEC_ALERT")
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=False,
                severity="FAIL",
                detail=(
                    f"Invoice IBAN ({extracted_iban}) does not match Vendor Master verified IBAN "
                    f"({master_iban} for {match.vendor_record.vendor_id})."
                ),
            )
        )
    elif invoice.bank_change_requested:
        res.remittance_safe = False
        res.validation_flags.append("REMITTANCE_BANK_CHANGE_ALERT")
        bank_str = f" ({invoice.remittance_bank_info})" if invoice.remittance_bank_info else ""
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=False,
                severity="FAIL",
                detail=f"Unverified bank change requested{bank_str}. Requires out-of-band Treasury callback.",
            )
        )
    else:
        verified_note = (
            f"Matches Vendor Master ({match.vendor_record.vendor_id})"
            if (extracted_iban and master_iban and extracted_iban == master_iban)
            else "No unauthorized remittance or IBAN deviations detected."
        )
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=True,
                severity="PASS",
                detail=verified_note,
            )
        )# 2. Remittance & Vendor Master IBAN Verification (BEC Protection)
    extracted_iban_match = re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", (invoice.remittance_bank_info or "").upper())
    extracted_iban = extracted_iban_match.group(0) if extracted_iban_match else None
    master_iban = (match.vendor_record.verified_iban or "").upper() if match.vendor_record else ""

    if extracted_iban and master_iban and extracted_iban != master_iban:
        res.remittance_safe = False
        res.validation_flags.append("IBAN_MISMATCH_BEC_ALERT")
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=False,
                severity="FAIL",
                detail=(
                    f"Invoice IBAN ({extracted_iban}) does not match Vendor Master verified IBAN "
                    f"({master_iban} for {match.vendor_record.vendor_id})."
                ),
            )
        )
    elif invoice.bank_change_requested:
        res.remittance_safe = False
        res.validation_flags.append("REMITTANCE_BANK_CHANGE_ALERT")
        bank_str = f" ({invoice.remittance_bank_info})" if invoice.remittance_bank_info else ""
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=False,
                severity="FAIL",
                detail=f"Unverified bank change requested{bank_str}. Requires out-of-band Treasury callback.",
            )
        )
    else:
        verified_note = (
            f"Matches Vendor Master ({match.vendor_record.vendor_id})"
            if (extracted_iban and master_iban and extracted_iban == master_iban)
            else "No unauthorized remittance or IBAN deviations detected."
        )
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Vendor Master Bank Control",
                passed=True,
                severity="PASS",
                detail=verified_note,
            )
        )

    # 3. OCR Extraction Confidence Check
    if invoice.confidence_score >= 0.85:
        res.checks.append(
            PolicyCheck(
                rule_name="Extraction Confidence Threshold",
                passed=True,
                severity="PASS",
                detail=f"Model confidence {int(invoice.confidence_score * 100)}% (>= 85% threshold)",
            )
        )
    else:
        res.validation_flags.append("LOW_OCR_CONFIDENCE")
        res.checks.append(
            PolicyCheck(
                rule_name="Extraction Confidence Threshold",
                passed=False,
                severity="WARN",
                detail=f"Model confidence {int(invoice.confidence_score * 100)}% is below 85% auto-approval floor",
            )
        )

    # 4. PO Currency, Cumulative Open-Balance & Financial Audit
    if not match.po_found or not match.matched_po:
        res.within_tolerance = False
        res.validation_flags.append("NO_PO_FOR_FINANCIAL_AUDIT")
        res.checks.append(
            PolicyCheck(
                rule_name="PO Financial Comparison",
                passed=False,
                severity="FAIL",
                detail="Cannot perform financial comparison without a valid ERP Purchase Order.",
            )
        )
        return res, None

    po = match.matched_po
    po_curr = po.currency.upper().strip()
    res.po_currency = po_curr

    if inv_curr != po_curr:
        res.currency_valid = False
        res.within_tolerance = False
        res.validation_flags.append(f"CURRENCY_MISMATCH ({inv_curr} vs {po_curr})")
        res.checks.append(
            PolicyCheck(
                rule_name="Currency & FX Integrity",
                passed=False,
                severity="FAIL",
                detail=f"Invoice billed in {inv_curr} but ERP PO {po.po_number} is denominated in {po_curr}.",
            )
        )
        return res, None

    res.checks.append(
        PolicyCheck(
            rule_name="Currency & FX Integrity",
            passed=True,
            severity="PASS",
            detail=f"Invoice currency ({inv_curr}) matches ERP PO currency ({po_curr}).",
        )
    )

    res.po_total = po.total_amount
    open_balance = round(max(po.total_amount - po.invoiced_amount, 0.0), 2)
    res.remaining_po_balance = open_balance
    res.variance_amount = round(invoice.total_amount - open_balance, 2)
    res.variance_pct = round((res.variance_amount / open_balance) * 100, 2) if open_balance > 0 else 100.0

    if res.variance_amount < -0.01:
        res.is_partial_delivery = True
        res.within_tolerance = True
        res.validation_flags.append("PARTIAL_DELIVERY_BILLING")
        res.checks.append(
            PolicyCheck(
                rule_name=f"{po.match_type.replace('_', '-')} PO Financial Comparison",
                passed=True,
                severity="PASS",
                detail=(
                    f"Partial billing ({inv_curr} {invoice.total_amount:,.2f} of {po_curr} {open_balance:,.2f} "
                    f"open PO balance; {po_curr} {abs(res.variance_amount):,.2f} remaining)."
                ),
            )
        )
    elif res.variance_pct <= TOLERANCE_PCT:
        res.within_tolerance = True
        res.checks.append(
            PolicyCheck(
                rule_name=f"{po.match_type.replace('_', '-')} PO Financial Comparison",
                passed=True,
                severity="PASS",
                detail=(
                    f"Variance {inv_curr} {res.variance_amount:+,.2f} ({res.variance_pct:+.2f}%) "
                    f"is within +{TOLERANCE_PCT:.1f}% policy tolerance (Open PO Balance: {po_curr} {open_balance:,.2f})."
                ),
            )
        )
    else:
        res.within_tolerance = False
        res.validation_flags.append(f"OVER_TOLERANCE (+{res.variance_pct:.2f}%)")
        res.checks.append(
            PolicyCheck(
                rule_name=f"{po.match_type.replace('_', '-')} PO Financial Comparison",
                passed=False,
                severity="FAIL",
                detail=(
                    f"Invoice {inv_curr} {invoice.total_amount:,.2f} exceeds open PO balance {po_curr} {open_balance:,.2f} "
                    f"by {inv_curr} {res.variance_amount:,.2f} (+{res.variance_pct:.2f}% > {TOLERANCE_PCT:.1f}% limit)."
                ),
            )
        )

    # 5. Line-Item Authorization & 3-Way Warehouse Receiving (GRN) Audit
    unapproved_lines = []
    grn_discrepancies = []

    for inv_item in invoice.line_items:
        best_po_item = None
        best_sim = 0.0
        for p_item in po.line_items:
            sim = _desc_similarity(inv_item.description, p_item.description)
            if sim > best_sim:
                best_sim = sim
                best_po_item = p_item

        if best_po_item is None or best_sim < 0.55:
            unapproved_lines.append(f"{inv_item.description} ({inv_curr} {inv_item.line_total:,.2f})")
            continue

        if abs(inv_item.unit_price - best_po_item.unit_price) > 0.01:
            unapproved_lines.append(
                f"Unit price mismatch on '{inv_item.description}': billed {inv_item.unit_price:,.2f} vs PO {best_po_item.unit_price:,.2f}"
            )
            continue

        cumulative_billed = best_po_item.billed_qty + inv_item.quantity
        if cumulative_billed > best_po_item.quantity:
            unapproved_lines.append(
                f"Cumulative billed qty ({int(cumulative_billed)}) exceeds PO ordered qty ({int(best_po_item.quantity)}) on '{inv_item.description}'"
            )
            continue

        # 3-Way Warehouse GRN Check for physical goods POs
        if po.match_type == "3_WAY":
            total_received = 0.0
            grn_refs = []
            for grn in match.goods_receipts:
                for g_item in grn.items:
                    if _desc_similarity(inv_item.description, g_item.description) >= 0.55:
                        total_received += g_item.received_qty
                        grn_refs.append(grn.grn_number)

            if cumulative_billed > total_received:
                grn_label = ", ".join(grn_refs) if grn_refs else "No GRN logged"
                grn_discrepancies.append(
                    f"'{inv_item.description}': cumulative billed {int(cumulative_billed)} units > "
                    f"warehouse received {int(total_received)} units ({grn_label})"
                )

    res.unmatched_line_items = unapproved_lines

    if unapproved_lines:
        res.validation_flags.append("UNAPPROVED_LINE_ITEM")
        res.checks.append(
            PolicyCheck(
                rule_name="Line-Item & Cumulative Qty Authorization",
                passed=False,
                severity="FAIL",
                detail="Unauthorized charge/qty detected: " + "; ".join(unapproved_lines),
            )
        )
    else:
        res.checks.append(
            PolicyCheck(
                rule_name="Line-Item & Cumulative Qty Authorization",
                passed=True,
                severity="PASS",
                detail=f"All {len(invoice.line_items)} line item(s) match authorized PO prices and open quantities.",
            )
        )

    if po.match_type == "3_WAY":
        if grn_discrepancies:
            res.three_way_grn_valid = False
            res.validation_flags.append("GRN_RECEIVING_SHORTFALL")
            res.checks.append(
                PolicyCheck(
                    rule_name="3-Way Warehouse Receiving (GRN) Audit",
                    passed=False,
                    severity="FAIL",
                    detail="Receiving discrepancy: " + "; ".join(grn_discrepancies),
                )
            )
        else:
            grn_ids = ", ".join(g.grn_number for g in match.goods_receipts) or "Verified"
            res.checks.append(
                PolicyCheck(
                    rule_name="3-Way Warehouse Receiving (GRN) Audit",
                    passed=True,
                    severity="PASS",
                    detail=f"Billed quantities verified against warehouse receipts ({grn_ids}).",
                )
            )

    return res, None