import io
import json
from pathlib import Path
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def build_erp_ledgers() -> None:
    data_dir = Path("data")
    data_dir.mkdir(exist_ok=True)

    # 1. Canonical Purchase Orders (with 2-Way vs 3-Way mode & cumulative drawdown state)
    purchase_orders = [
        {
            "po_number": "PO-2026-101",
            "vendor_name": "Apex Cloud Services Inc.",
            "currency": "USD",
            "status": "OPEN",
            "match_type": "2_WAY",
            "subtotal": 4100.00,
            "tax_amount": 410.00,
            "total_amount": 4510.00,
            "invoiced_amount": 0.00,
            "line_items": [
                {
                    "description": "Dedicated GPU Compute Cluster (Monthly)",
                    "quantity": 2,
                    "billed_qty": 0,
                    "unit_price": 1800.00,
                    "line_total": 3600.00,
                },
                {
                    "description": "Enterprise S3 Backup Storage (10TB)",
                    "quantity": 1,
                    "billed_qty": 0,
                    "unit_price": 500.00,
                    "line_total": 500.00,
                },
            ],
        },
        {
            "po_number": "PO-2026-104",
            "vendor_name": "Northstar Logistics Corp",
            "currency": "USD",
            "status": "OPEN",
            "match_type": "3_WAY",
            "subtotal": 5000.00,
            "tax_amount": 0.00,
            "total_amount": 5000.00,
            "invoiced_amount": 0.00,
            "line_items": [
                {
                    "description": "Heavy-Duty Pallet Crates (Model X4)",
                    "quantity": 100,
                    "billed_qty": 0,
                    "unit_price": 50.00,
                    "line_total": 5000.00,
                }
            ],
        },
        {
            "po_number": "PO-2026-108",
            "vendor_name": "Metro Packaging Co.",
            "currency": "USD",
            "status": "OPEN",
            "match_type": "3_WAY",
            "subtotal": 1200.00,
            "tax_amount": 96.00,
            "total_amount": 1296.00,
            "invoiced_amount": 0.00,
            "line_items": [
                {
                    "description": "Custom Branded Shipping Boxes (Bundle of 500)",
                    "quantity": 4,
                    "billed_qty": 0,
                    "unit_price": 250.00,
                    "line_total": 1000.00,
                },
                {
                    "description": "Biodegradable Void Fill Packing Peanuts",
                    "quantity": 2,
                    "billed_qty": 0,
                    "unit_price": 100.00,
                    "line_total": 200.00,
                },
            ],
        },
        {
            "po_number": "PO-2026-112",
            "vendor_name": "Summit Office Supply Ltd",
            "currency": "USD",
            "status": "CLOSED",
            "match_type": "3_WAY",
            "subtotal": 1600.00,
            "tax_amount": 128.00,
            "total_amount": 1728.00,
            "invoiced_amount": 1728.00,
            "line_items": [
                {
                    "description": "Ergonomic Mesh Task Chairs",
                    "quantity": 5,
                    "billed_qty": 5,
                    "unit_price": 320.00,
                    "line_total": 1600.00,
                }
            ],
        },
        {
            "po_number": "PO-2026-115",
            "vendor_name": "Vanguard Cyber Defense GmbH",
            "currency": "USD",
            "status": "OPEN",
            "match_type": "2_WAY",
            "subtotal": 3200.00,
            "tax_amount": 0.00,
            "total_amount": 3200.00,
            "invoiced_amount": 0.00,
            "line_items": [
                {
                    "description": "Zero-Trust Endpoint Security Licenses",
                    "quantity": 10,
                    "billed_qty": 0,
                    "unit_price": 320.00,
                    "line_total": 3200.00,
                }
            ],
        },
    ]

    with open(data_dir / "purchase_orders.json", "w") as f:
        json.dump(purchase_orders, f, indent=2)

    # 2. Warehouse Goods Receipt Notes (GRN) for 3-Way Match
    goods_receipts = [
        {
            "grn_number": "GRN-2026-801",
            "po_number": "PO-2026-104",
            "received_date": "2026-11-24",
            "warehouse_location": "DAL-FC-02",
            "items": [
                {
                    "description": "Heavy-Duty Pallet Crates (Model X4)",
                    "received_qty": 45,
                }
            ],
        },
        {
            "grn_number": "GRN-2026-805",
            "po_number": "PO-2026-108",
            "received_date": "2026-11-26",
            "warehouse_location": "DAL-FC-02",
            "items": [
                {
                    "description": "Custom Branded Shipping Boxes (Bundle of 500)",
                    "received_qty": 4,
                },
                {
                    "description": "Biodegradable Void Fill Packing Peanuts",
                    "received_qty": 2,
                },
            ],
        },
        {
            "grn_number": "GRN-2026-790",
            "po_number": "PO-2026-112",
            "received_date": "2026-11-17",
            "warehouse_location": "NYC-HQ-01",
            "items": [
                {
                    "description": "Ergonomic Mesh Task Chairs",
                    "received_qty": 5,
                }
            ],
        },
    ]

    with open(data_dir / "goods_receipts.json", "w") as f:
        json.dump(goods_receipts, f, indent=2)

def build_vendor_master() -> None:
    data_dir = Path("data")
    data_dir.mkdir(exist_ok=True)

    vendors = [
        {
            "vendor_id": "VND-1001",
            "legal_name": "Apex Cloud Services Inc.",
            "aliases": ["Apex Cloud", "Apex Cloud Services"],
            "verified_currency": "USD",
            "verified_iban": "US64SVBKUS6S3300958879",
            "verified_swift": "SVBKUS6S",
            "status": "ACTIVE",
        },
        {
            "vendor_id": "VND-1002",
            "legal_name": "Northstar Logistics Corp",
            "aliases": ["Northstar Logistics", "Northstar Freight"],
            "verified_currency": "USD",
            "verified_iban": "US89CHASUS330011223344",
            "verified_swift": "CHASUS33",
            "status": "ACTIVE",
        },
        {
            "vendor_id": "VND-1003",
            "legal_name": "Metro Packaging Co.",
            "aliases": ["Metro Packaging"],
            "verified_currency": "USD",
            "verified_iban": "US12BOFAUS3N0099887766",
            "verified_swift": "BOFAUS3N",
            "status": "ACTIVE",
        },
        {
            "vendor_id": "VND-1004",
            "legal_name": "Summit Office Supply Ltd",
            "aliases": ["Summit Office Supply"],
            "verified_currency": "USD",
            "verified_iban": "US44WFBIUS6S0055443322",
            "verified_swift": "WFBIUS6S",
            "status": "ACTIVE",
        },
        {
            "vendor_id": "VND-1005",
            "legal_name": "Vanguard Cyber Defense GmbH",
            "aliases": ["Vanguard Cyber Defense"],
            "verified_currency": "USD",
            "verified_iban": "DE44500105175407324931",
            "verified_swift": "INGDDEFFXXX",
            "status": "ACTIVE",
        },
    ]

    with open(data_dir / "vendor_master.json", "w") as f:
        json.dump(vendors, f, indent=2)

def _draw_standard_invoice(
    filepath: Path,
    vendor: str,
    inv_num: str,
    inv_date: str,
    po_num: str,
    bill_to: str,
    items: list[tuple[str, int, str, str]],
    subtotal: str,
    tax: str,
    total: str,
    footer_lines: list[str],
) -> None:
    c = canvas.Canvas(str(filepath), pagesize=letter)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(50, 740, vendor)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, 720, "INVOICE")

    c.setFont("Helvetica", 10)
    c.drawString(50, 695, f"Invoice Number: {inv_num}")
    c.drawString(50, 680, f"Invoice Date: {inv_date}")
    c.drawString(50, 665, f"Purchase Order: {po_num}")
    c.drawString(50, 650, f"Bill To: {bill_to}")

    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, 615, "Description")
    c.drawString(320, 615, "Qty")
    c.drawString(380, 615, "Unit Price")
    c.drawString(470, 615, "Line Total")
    c.line(50, 610, 540, 610)

    y = 592
    c.setFont("Helvetica", 10)
    for desc, qty, unit_p, line_t in items:
        c.drawString(50, y, desc)
        c.drawString(320, y, str(qty))
        c.drawString(380, y, unit_p)
        c.drawString(470, y, line_t)
        y -= 18

    y -= 12
    c.line(350, y + 12, 540, y + 12)
    c.drawString(380, y, "Subtotal:")
    c.drawString(470, y, subtotal)
    c.drawString(380, y - 16, "Tax:")
    c.drawString(470, y - 16, tax)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(380, y - 34, "TOTAL DUE:")
    c.drawString(470, y - 34, total)

    fy = y - 80
    c.setFont("Helvetica", 9)
    for line in footer_lines:
        c.drawString(50, fy, line)
        fy -= 14

    c.save()


def _draw_scanned_duplicate(filepath: Path) -> None:
    img = Image.new("RGB", (850, 1100), color=(247, 245, 240))
    draw = ImageDraw.Draw(img)
    lines = [
        (70, 80, "SUMMIT OFFICE SUPPLY LTD"),
        (70, 110, "----------------------------------------"),
        (70, 145, "INVOICE NO: INV-SOS-3391"),
        (70, 175, "DATE: Nov 18, 2026"),
        (70, 205, "PO NUMBER: [Not Provided]"),
        (70, 270, "ITEM: Ergonomic Mesh Task Chairs"),
        (70, 300, "QTY: 5   |   UNIT PRICE: $320.00   |   AMOUNT: $1,600.00"),
        (70, 370, "SUBTOTAL: $1,600.00"),
        (70, 400, "SALES TAX (8%): $128.00"),
        (70, 430, "TOTAL AMOUNT DUE: $1,728.00"),
        (70, 500, "STAMP: SCANNED COPY - RECEIVED BY MAILROOM"),
    ]
    for x, y, text in lines:
        draw.text((x, y), text, fill=(35, 35, 35))

    tilted = img.rotate(1.4, expand=False, fillcolor=(242, 240, 234))
    buf = io.BytesIO()
    tilted.save(buf, format="JPEG", quality=68)
    buf.seek(0)

    c = canvas.Canvas(str(filepath), pagesize=letter)
    c.drawImage(ImageReader(buf), 0, 0, width=612, height=792)
    c.save()


def build_sample_pdfs() -> None:
    out_dir = Path("sample_invoices")
    out_dir.mkdir(exist_ok=True)

    _draw_standard_invoice(
        out_dir / "1_happy_path_apex_cloud.pdf",
        vendor="Apex Cloud Services Inc.",
        inv_num="INV-AC-9041",
        inv_date="2026-11-25",
        po_num="PO-2026-101",
        bill_to="Zamp Enterprise Operations",
        items=[
            ("Dedicated GPU Compute Cluster (Monthly)", 2, "$1,800.00", "$3,600.00"),
            ("Enterprise S3 Backup Storage (10TB)", 1, "$500.00", "$500.00"),
        ],
        subtotal="$4,100.00",
        tax="$410.00",
        total="$4,510.00",
        footer_lines=["Thank you for your business. Net 30 terms."],
    )

    _draw_standard_invoice(
        out_dir / "2_partial_delivery_northstar.pdf",
        vendor="Northstar Logistics Corp",
        inv_num="NS-2026-4410",
        inv_date="2026-11-26",
        po_num="PO-2026-104",
        bill_to="Zamp Warehouse Fulfillment",
        items=[("Heavy-Duty Pallet Crates (Model X4)", 60, "$50.00", "$3,000.00")],
        subtotal="$3,000.00",
        tax="$0.00",
        total="$3,000.00",
        footer_lines=[
            "Shipment Note: Partial Delivery Batch 1 of 2 (60 units shipped).",
            "Remaining 40 units scheduled for December delivery.",
        ],
    )

    _draw_standard_invoice(
        out_dir / "3_hidden_surcharge_metro.pdf",
        vendor="Metro Packaging Co.",
        inv_num="MP-7782",
        inv_date="2026-11-27",
        po_num="PO-2026-108",
        bill_to="Zamp Procurement",
        items=[
            ("Custom Branded Shipping Boxes (Bundle of 500)", 4, "$250.00", "$1,000.00"),
            ("Biodegradable Void Fill Packing Peanuts", 2, "$100.00", "$200.00"),
            ("Expedited Regional Fuel & Handling Surcharge", 1, "$85.00", "$85.00"),
        ],
        subtotal="$1,285.00",
        tax="$96.00",
        total="$1,381.00",
        footer_lines=["Includes seasonal carrier fuel adjustment."],
    )

    _draw_scanned_duplicate(out_dir / "4_scanned_duplicate_summit.pdf")

    _draw_standard_invoice(
        out_dir / "5_currency_remittance_fraud.pdf",
        vendor="Vanguard Cyber Defense GmbH",
        inv_num="VCD-2026-889",
        inv_date="2026-12-01",
        po_num="PO-2026-115",
        bill_to="Zamp Enterprise Security",
        items=[("Zero-Trust Endpoint Security Licenses", 10, "EUR 320.00", "EUR 3,200.00")],
        subtotal="EUR 3,200.00",
        tax="EUR 0.00",
        total="EUR 3,200.00",
        footer_lines=[
            "IMPORTANT REMITTANCE UPDATE:",
            "Please disregard prior wire instructions. Remit funds to our NEW bank account:",
            "IBAN: DE89370400440532013000 | SWIFT: COBADEFFXXX (Updated Dec 2026)",
        ],
    )


if __name__ == "__main__":
    build_erp_ledgers()
    build_vendor_master()
    build_sample_pdfs()
    print("Generated canonical purchase_orders.json, goods_receipts.json, and all 5 sample PDFs.")