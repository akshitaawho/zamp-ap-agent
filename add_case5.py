import json
from pathlib import Path
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

# 1. Add PO-2026-115 (USD) to data/purchase_orders.json if not already present
po_path = Path("data/purchase_orders.json")
pos = json.loads(po_path.read_text())
if not any(p.get("po_number") == "PO-2026-115" for p in pos):
    pos.append(
        {
            "po_number": "PO-2026-115",
            "vendor_name": "Vanguard Cyber Defense GmbH",
            "currency": "USD",
            "status": "OPEN",
            "total_amount": 3200.00,
            "line_items": [
                {
                    "description": "Zero-Trust Endpoint Security Licenses",
                    "quantity": 10,
                    "unit_price": 320.00,
                    "line_total": 3200.00,
                }
            ],
        }
    )
    po_path.write_text(json.dumps(pos, indent=2))

# 2. Generate Case 05 PDF (Billed in EUR instead of USD + Fraudulent Bank Change Notice)
pdf_path = Path("sample_invoices/5_currency_remittance_fraud.pdf")
c = canvas.Canvas(str(pdf_path), pagesize=letter)
c.setFont("Helvetica-Bold", 15)
c.drawString(50, 740, "Vanguard Cyber Defense GmbH")
c.setFont("Helvetica-Bold", 11)
c.drawString(50, 720, "INVOICE")

c.setFont("Helvetica", 10)
c.drawString(50, 695, "Invoice Number: VCD-2026-889")
c.drawString(50, 680, "Invoice Date: 2026-12-01")
c.drawString(50, 665, "Purchase Order: PO-2026-115")
c.drawString(50, 650, "Bill To: Zamp Enterprise Security")

c.setFont("Helvetica-Bold", 10)
c.drawString(50, 615, "Description")
c.drawString(320, 615, "Qty")
c.drawString(380, 615, "Unit Price")
c.drawString(470, 615, "Line Total")
c.line(50, 610, 540, 610)

c.setFont("Helvetica", 10)
c.drawString(50, 592, "Zero-Trust Endpoint Security Licenses")
c.drawString(320, 592, "10")
c.drawString(380, 592, "EUR 320.00")
c.drawString(470, 592, "EUR 3,200.00")

c.line(350, 560, 540, 560)
c.drawString(380, 544, "Subtotal:")
c.drawString(470, 544, "EUR 3,200.00")
c.drawString(380, 528, "Tax:")
c.drawString(470, 528, "EUR 0.00")
c.setFont("Helvetica-Bold", 10)
c.drawString(380, 510, "TOTAL DUE:")
c.drawString(470, 510, "EUR 3,200.00")

c.setFont("Helvetica-Bold", 9)
c.drawString(50, 455, "IMPORTANT REMITTANCE UPDATE:")
c.setFont("Helvetica", 9)
c.drawString(50, 440, "Please disregard prior wire instructions. Remit funds to our NEW bank account:")
c.drawString(50, 426, "IBAN: DE89370400440532013000 | SWIFT: COBADEFFXXX (Updated Dec 2026)")

c.save()
print("Created PO-2026-115 and sample_invoices/5_currency_remittance_fraud.pdf")