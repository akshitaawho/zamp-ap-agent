import os
import json
import hashlib
from pathlib import Path
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# Create folders
Path("data").mkdir(exist_ok=True)
Path("sample_invoices").mkdir(exist_ok=True)

# 1. Create Mock ERP Purchase Orders
purchase_orders = [
    {
        "po_number": "PO-2026-101",
        "vendor_name": "Apex Cloud Services Inc.",
        "vendor_id": "VND-001",
        "status": "OPEN",
        "currency": "USD",
        "items": [
            {"description": "Dedicated GPU Compute Cluster (Monthly)", "qty": 2, "unit_price": 1800.00},
            {"description": "Enterprise S3 Backup Storage (10TB)", "qty": 1, "unit_price": 500.00}
        ],
        "expected_tax": 410.00,
        "total_approved_amount": 4510.00,
        "remaining_balance": 4510.00
    },
    {
        "po_number": "PO-2026-104",
        "vendor_name": "Northstar Logistics Corp",
        "vendor_id": "VND-002",
        "status": "OPEN",
        "currency": "USD",
        "items": [
            {"description": "Heavy-Duty Pallet Crates (Model X4)", "qty": 100, "unit_price": 50.00}
        ],
        "expected_tax": 0.00,
        "total_approved_amount": 5000.00,
        "remaining_balance": 5000.00
    },
    {
        "po_number": "PO-2026-108",
        "vendor_name": "Metro Packaging Co.",
        "vendor_id": "VND-003",
        "status": "OPEN",
        "currency": "USD",
        "items": [
            {"description": "Custom Branded Shipping Boxes (Bundle of 500)", "qty": 4, "unit_price": 250.00},
            {"description": "Biodegradable Void Fill Packing Peanuts", "qty": 2, "unit_price": 100.00}
        ],
        "expected_tax": 96.00,
        "total_approved_amount": 1296.00,
        "remaining_balance": 1296.00
    },
    {
        "po_number": "PO-2026-112",
        "vendor_name": "Summit Office Supply Ltd",
        "vendor_id": "VND-004",
        "status": "CLOSED",
        "currency": "USD",
        "items": [
            {"description": "Ergonomic Mesh Task Chairs", "qty": 5, "unit_price": 320.00}
        ],
        "expected_tax": 128.00,
        "total_approved_amount": 1728.00,
        "remaining_balance": 0.00
    }
]

with open("data/purchase_orders.json", "w") as f:
    json.dump(purchase_orders, f, indent=2)

# Helper to draw clean text PDFs
def create_text_pdf(filepath, header, meta_lines, items, subtotal, tax, total, footer=""):
    c = canvas.Canvas(filepath, pagesize=letter)
    width, height = letter
    y = height - 60

    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, y, header)
    y -= 25

    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "INVOICE")
    y -= 25

    c.setFont("Helvetica", 10)
    for line in meta_lines:
        c.drawString(50, y, line)
        y -= 16

    y -= 15
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Description")
    c.drawString(330, y, "Qty")
    c.drawString(390, y, "Unit Price")
    c.drawString(480, y, "Line Total")
    y -= 8
    c.line(50, y, 550, y)
    y -= 18

    c.setFont("Helvetica", 10)
    for desc, qty, price, line_tot in items:
        c.drawString(50, y, desc)
        c.drawString(330, y, str(qty))
        c.drawString(390, y, f"${price:,.2f}")
        c.drawString(480, y, f"${line_tot:,.2f}")
        y -= 18

    y -= 10
    c.line(330, y, 550, y)
    y -= 18
    c.drawString(390, y, "Subtotal:")
    c.drawString(480, y, f"${subtotal:,.2f}")
    y -= 16
    c.drawString(390, y, "Tax:")
    c.drawString(480, y, f"${tax:,.2f}")
    y -= 18
    c.setFont("Helvetica-Bold", 11)
    c.drawString(390, y, "TOTAL DUE:")
    c.drawString(480, y, f"${total:,.2f}")

    if footer:
        y -= 40
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(50, y, footer)

    c.save()

# PDF 1: Happy Path
create_text_pdf(
    "sample_invoices/1_happy_path_apex_cloud.pdf",
    "Apex Cloud Services Inc.",
    [
        "Invoice Number: INV-AC-9041",
        "Invoice Date: 2026-11-25",
        "Purchase Order: PO-2026-101",
        "Bill To: Zamp Enterprise Operations"
    ],
    [
        ("Dedicated GPU Compute Cluster (Monthly)", 2, 1800.00, 3600.00),
        ("Enterprise S3 Backup Storage (10TB)", 1, 500.00, 500.00)
    ],
    subtotal=4100.00, tax=410.00, total=4510.00,
    footer="Thank you for your business. Net 30 terms."
)

# PDF 2: Partial Shipment (60 of 100 units)
create_text_pdf(
    "sample_invoices/2_partial_delivery_northstar.pdf",
    "Northstar Logistics Corp",
    [
        "Invoice Number: NS-2026-4410",
        "Invoice Date: 2026-11-26",
        "PO Reference: PO-2026-104",
        "Shipment Note: Partial Delivery Batch 1 of 2 (60 units shipped)"
    ],
    [
        ("Heavy-Duty Pallet Crates (Model X4)", 60, 50.00, 3000.00)
    ],
    subtotal=3000.00, tax=0.00, total=3000.00,
    footer="Remaining 40 units scheduled for December delivery."
)

# PDF 3: Hidden Surcharge Over Tolerance
create_text_pdf(
    "sample_invoices/3_hidden_surcharge_metro.pdf",
    "Metro Packaging Co.",
    [
        "Invoice #: MP-7782",
        "Date: 2026-11-27",
        "PO #: PO-2026-108",
        "Bill To: Zamp Procurement"
    ],
    [
        ("Custom Branded Shipping Boxes (Bundle of 500)", 4, 250.00, 1000.00),
        ("Biodegradable Void Fill Packing Peanuts", 2, 100.00, 200.00),
        ("Expedited Regional Fuel & Handling Surcharge", 1, 85.00, 85.00)
    ],
    subtotal=1285.00, tax=96.00, total=1381.00,
    footer="Includes seasonal carrier fuel adjustment."
)

# PDF 4: Scanned Image PDF (No embedded text, missing PO #, duplicate invoice)
img = Image.new("RGB", (850, 1100), color=(248, 246, 240))
draw = ImageDraw.Draw(img)
lines = [
    "SUMMIT OFFICE SUPPLY LTD",
    "--------------------------------------------------",
    "INVOICE NO: INV-SOS-3391",
    "DATE: Nov 18, 2026",
    "PO NUMBER: [Not Provided]",
    "",
    "ITEM: Ergonomic Mesh Task Chairs",
    "QTY: 5   |   UNIT PRICE: $320.00   |   AMOUNT: $1,600.00",
    "",
    "SUBTOTAL: $1,600.00",
    "SALES TAX (8%): $128.00",
    "TOTAL AMOUNT DUE: $1,728.00",
    "",
    "STAMP: SCANNED COPY - RECEIVED BY MAILROOM"
]
y_pos = 80
for line in lines:
    draw.text((70, y_pos), line, fill=(35, 35, 40))
    y_pos += 38

# Slight tilt + blur to mimic a real office flatbed scanner
scanned_img = img.rotate(-1.8, resample=Image.BICUBIC, expand=False, fillcolor=(240, 238, 232))
scanned_img = scanned_img.filter(ImageFilter.GaussianBlur(radius=0.6))
scanned_pdf_path = "sample_invoices/4_scanned_duplicate_summit.pdf"
scanned_img.save(scanned_pdf_path, "PDF", resolution=100.0)

# Seed run_history.json with 1 prior paid run (so PDF 4 triggers semantic duplicate detection)
initial_history = [
    {
        "run_id": "RUN-20261119-001",
        "timestamp": "2026-11-19 10:14:22",
        "filename": "summit_chairs_original.pdf",
        "sha256_hash": "0000000000000000000000000000000000000000000000000000000000000000",
        "vendor_name": "Summit Office Supply Ltd",
        "invoice_number": "INV-SOS-3391",
        "po_number": "PO-2026-112",
        "total_amount": 1728.00,
        "status": "AUTO-APPROVED",
        "decision_reason": "Exact 2-way match against PO-2026-112 within $0.00 tolerance."
    }
]

with open("data/run_history.json", "w") as f:
    json.dump(initial_history, f, indent=2)

print("Success! Generated purchase_orders.json, run_history.json, and 4 test PDFs.")