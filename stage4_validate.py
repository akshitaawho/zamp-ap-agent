import re
from difflib import SequenceMatcher
from typing import Optional
from pydantic import BaseModel, Field
from stage2_extract import ExtractedInvoice
from stage3_match import MatchResult, get_po_items, get_po_total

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
    is_partial_delivery: bool = False
    within_tolerance: bool = True

    po_currency: str = "USD"
    invoice_currency: str = "USD"
    po_total: float = 0.0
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

    # 2. Remittance & Bank-Change Fraud Control (BEC Protection)
    if invoice.bank_change_requested:
        res.remittance_safe = False
        res.validation_flags.append("REMITTANCE_BANK_CHANGE_ALERT")
        bank_str = f" ({invoice.remittance_bank_info})" if invoice.remittance_bank_info else ""
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Bank Fraud Control",
                passed=False,
                severity="FAIL",
                detail=f"New/updated bank instructions detected{bank_str}. Requires out-of-band Treasury callback.",
            )
        )
    else:
        res.checks.append(
            PolicyCheck(
                rule_name="Remittance & Bank Fraud Control",
                passed=True,
                severity="PASS",
                detail="No unauthorized remittance or bank routing changes requested.",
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

    # 4. PO Currency, Financial & Line-Item Audit
    if not match.po_found or not match.matched_po:
        res.within_tolerance = False
        res.validation_flags.append("NO_PO_FOR_FINANCIAL_AUDIT")
        res.checks.append(
            PolicyCheck(
                rule_name="2-Way PO Financial Comparison",
                passed=False,
                severity="FAIL",
                detail="Cannot perform 2-way financial comparison without a valid ERP Purchase Order.",
            )
        )
        return res, None

    po = match.matched_po
    po_curr = (po.get("currency") or "USD").upper().strip()
    res.po_currency = po_curr

    # Currency Integrity Check (prevents EUR vs USD silent overpayment)
    if inv_curr != po_curr:
        res.currency_valid = False
        res.within_tolerance = False
        res.validation_flags.append(f"CURRENCY_MISMATCH ({inv_curr} vs {po_curr})")
        res.checks.append(
            PolicyCheck(
                rule_name="Currency & FX Integrity",
                passed=False,
                severity="FAIL",
                detail=f"Invoice billed in {inv_curr} but ERP PO {po.get('po_number')} is denominated in {po_curr}.",
            )
        )
        return res, None
    else:
        res.checks.append(
            PolicyCheck(
                rule_name="Currency & FX Integrity",
                passed=True,
                severity="PASS",
                detail=f"Invoice currency ({inv_curr}) matches ERP PO currency ({po_curr}).",
            )
        )

    po_total = get_po_total(po)
    res.po_total = po_total
    res.variance_amount = round(invoice.total_amount - po_total, 2)
    res.variance_pct = round((res.variance_amount / po_total) * 100, 2) if po_total > 0 else 0.0

    if res.variance_amount < -0.01:
        res.is_partial_delivery = True
        res.within_tolerance = True
        res.validation_flags.append("PARTIAL_DELIVERY_BILLING")
        res.checks.append(
            PolicyCheck(
                rule_name="2-Way PO Financial Comparison",
                passed=False,
                severity="WARN",
                detail=(
                    f"Partial billing detected: Invoice {inv_curr} {invoice.total_amount:,.2f} vs "
                    f"PO {po_curr} {po_total:,.2f} ({po_curr} {abs(res.variance_amount):,.2f} remaining)."
                ),
            )
        )
    elif res.variance_pct <= TOLERANCE_PCT:
        res.within_tolerance = True
        res.checks.append(
            PolicyCheck(
                rule_name="2-Way PO Financial Comparison",
                passed=True,
                severity="PASS",
                detail=(
                    f"Variance {inv_curr} {res.variance_amount:+,.2f} ({res.variance_pct:+.2f}%) "
                    f"is within +{TOLERANCE_PCT:.1f}% policy tolerance."
                ),
            )
        )
    else:
        res.within_tolerance = False
        res.validation_flags.append(f"OVER_TOLERANCE (+{res.variance_pct:.2f}%)")
        res.checks.append(
            PolicyCheck(
                rule_name="2-Way PO Financial Comparison",
                passed=False,
                severity="FAIL",
                detail=(
                    f"Invoice {inv_curr} {invoice.total_amount:,.2f} exceeds PO {po_curr} {po_total:,.2f} by "
                    f"{inv_curr} {res.variance_amount:,.2f} (+{res.variance_pct:.2f}% > {TOLERANCE_PCT:.1f}% limit)."
                ),
            )
        )

    # 5. Line-Item Authorization Audit
    po_items = get_po_items(po)
    unapproved_lines = []
    qty_shortfalls = []

    for inv_item in invoice.line_items:
        best_po_item = None
        best_sim = 0.0
        for p_item in po_items:
            p_desc = p_item.get("description") or p_item.get("item") or p_item.get("name") or ""
            sim = _desc_similarity(inv_item.description, p_desc)
            if sim > best_sim:
                best_sim = sim
                best_po_item = p_item

        if best_po_item is None or best_sim < 0.55:
            unapproved_lines.append(f"{inv_item.description} ({inv_curr} {inv_item.line_total:,.2f})")
        else:
            po_qty = float(best_po_item.get("quantity", best_po_item.get("qty", 0)))
            po_unit = float(best_po_item.get("unit_price", best_po_item.get("price", 0)))
            if abs(inv_item.unit_price - po_unit) > 0.01:
                unapproved_lines.append(
                    f"Unit price mismatch on '{inv_item.description}': billed {inv_item.unit_price:,.2f} vs PO {po_unit:,.2f}"
                )
            elif inv_item.quantity < po_qty:
                qty_shortfalls.append(
                    f"{inv_item.description}: billed {int(inv_item.quantity)} of {int(po_qty)} ordered units"
                )

    res.unmatched_line_items = unapproved_lines

    if unapproved_lines:
        res.validation_flags.append("UNAPPROVED_LINE_ITEM")
        res.checks.append(
            PolicyCheck(
                rule_name="Line-Item Authorization",
                passed=False,
                severity="FAIL",
                detail="Unauthorized charge detected: " + "; ".join(unapproved_lines),
            )
        )
    elif qty_shortfalls:
        res.validation_flags.append("PARTIAL_QUANTITY_BILLED")
        res.checks.append(
            PolicyCheck(
                rule_name="Line-Item Authorization",
                passed=False,
                severity="WARN",
                detail="Partial quantity billed: " + "; ".join(qty_shortfalls),
            )
        )
    else:
        res.checks.append(
            PolicyCheck(
                rule_name="Line-Item Authorization",
                passed=True,
                severity="PASS",
                detail=f"All {len(invoice.line_items)} line item(s) match authorized PO quantities and unit prices.",
            )
        )

    return res, None