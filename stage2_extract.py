import os
import time
from typing import Optional
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from stage1_intake import IngestionPacket

load_dotenv()


class LineItem(BaseModel):
    description: str = Field(description="Exact item or service description printed on the invoice")
    quantity: float = Field(description="Numeric quantity billed")
    unit_price: float = Field(description="Unit price per item before tax")
    line_total: float = Field(description="Total amount for this line item")


class ExtractedInvoice(BaseModel):
    vendor_name: str = Field(description="Legal or trading name of the billing vendor")
    invoice_number: str = Field(description="Unique invoice identifier printed on the document")
    invoice_date: Optional[str] = Field(default=None, description="Invoice date in YYYY-MM-DD format if available")
    po_number: Optional[str] = Field(
        default=None,
        description="Purchase Order reference (e.g., PO-2026-101). Return null if missing or '[Not Provided]'.",
    )
    currency: str = Field(default="USD", description="3-letter ISO currency code (e.g., USD, EUR, GBP)")
    line_items: list[LineItem] = Field(description="All itemized charges, products, services, or surcharges")
    subtotal: float = Field(description="Pre-tax subtotal printed on the invoice")
    tax_amount: float = Field(default=0.0, description="Total tax amount printed on the invoice; 0.0 if none")
    total_amount: float = Field(description="Final total amount due printed on the invoice")
    remittance_bank_info: Optional[str] = Field(
        default=None,
        description="Bank name, IBAN, SWIFT, routing, or account number printed on the invoice if present",
    )
    bank_change_requested: bool = Field(
        default=False,
        description="True if the invoice mentions updated, new, or changed bank/remittance/wiring instructions",
    )
    confidence_score: float = Field(
        description="Self-assessed extraction confidence between 0.0 and 1.0 based on legibility and clarity"
    )
    extraction_notes: list[str] = Field(
        default_factory=list,
        description="Any anomalies noticed while reading: missing PO, blurry scan, bank changes, or surcharges",
    )


class ExtractionResult(BaseModel):
    invoice: ExtractedInvoice
    model_used: str
    latency_ms: int


EXTRACTION_RULES = """
You are an enterprise Accounts Payable extraction engine.
Extract structured billing data from the attached vendor invoice PDF with strict numerical precision.
Rules:
1. Extract EVERY line item individually, including any shipping, fuel, or handling surcharges.
2. Do NOT calculate or correct math errors — extract the exact numbers printed on the document.
3. Detect exact currency code (USD, EUR, GBP, INR, etc.) from currency symbols (€, £, $, ₹) or ISO codes.
4. If the Purchase Order (PO) number is blank, missing, or says '[Not Provided]', set po_number to null and add a note in extraction_notes.
5. Inspect remittance/payment instructions carefully: extract any bank/routing/account numbers into remittance_bank_info, and set bank_change_requested=true if the document claims bank details were updated or changed.
6. For scanned or tilted documents, inspect carefully and reflect legibility in confidence_score.
"""


def run_stage2_extract(packet: IngestionPacket) -> tuple[Optional[ExtractionResult], Optional[str]]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "GEMINI_API_KEY is missing in your .env file."

    start_time = time.perf_counter()
    model_name = "gemini-2.5-flash"

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )

        pdf_part = types.Part.from_bytes(
            data=packet.raw_bytes,
            mime_type="application/pdf",
        )

        full_prompt = (
            f"{EXTRACTION_RULES}\n"
            f"Extract all invoice fields from '{packet.filename}'. "
            f"Document intake classification: {packet.doc_mode}."
        )

        response = client.models.generate_content(
            model=model_name,
            contents=[pdf_part, full_prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ExtractedInvoice,
                temperature=0.0,
            ),
        )

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        if not response.text:
            return None, "Gemini returned an empty response."

        parsed_invoice = ExtractedInvoice.model_validate_json(response.text)

        return (
            ExtractionResult(
                invoice=parsed_invoice,
                model_used=model_name,
                latency_ms=elapsed_ms,
            ),
            None,
        )

    except Exception as e:
        return None, f"Gemini Extraction Error: {e}"