"""Generate synthetic invoices and labels without using third-party financial data."""
from dataclasses import dataclass
import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from openpyxl import Workbook
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
import xlwt


FIELD_HEADERS = ["Invoice number", "Invoice date", "Supplier", "Customer", "Subtotal", "Tax", "Total", "Currency"]
ITEM_HEADERS = ["Description", "Quantity", "Unit price", "Amount"]
FONT_PATHS = ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf")


@dataclass
class Case:
    path: Path
    expected: list
    expected_failure: bool = False


def invoice(index, total="110.00", description="Laptop stand"):
    return {"number": f"LL-{index:04}", "date": "2026-03-17", "supplier": "Cedar Supply",
            "customer": "Birch Studio", "subtotal": "100.00", "tax": "10.00",
            "total": total, "currency": "USD",
            "line_items": [{"description": description, "quantity": "2", "unit_price": "50.00", "amount": "100.00"}]}


def lines(data):
    return ["INVOICE", *(f"{label}: {data[key]}" for label, key in zip(FIELD_HEADERS, list(data)[:8])),
            *("Item: " + " | ".join(str(value) for value in item.values()) for item in data["line_items"])]


def varied_lines(data):
    """A second layout: unlabeled title, label on its own line, symbols, a tax rate and a header row."""
    item = data["line_items"][0]
    return ["INVOICE", f"Invoice No. {data['number']}", "Issue date: 17-Mar-2026", f"From: {data['supplier']}",
            "Bill To:", data["customer"], "Description | Qty | Unit price | Amount",
            f"{item['description']} | {item['quantity']} | ${item['unit_price']} | ${item['amount']}",
            f"Subtotal: ${data['subtotal']}", f"VAT (10%): ${data['tax']}",
            f"Total Amount Due: {data['currency']} {data['total']}"]


def digital_pdf(path, invoices, pages=None, layout=None):
    pdf = Canvas(str(path), invariant=True)
    for data in invoices:
        block = pdf.beginText(60, 760)
        block.setFont("Helvetica", 16)
        block.setLeading(24)
        for line in (layout or lines)(data):
            block.textLine(line)
        pdf.drawText(block)
        pdf.showPage()
    if pages:
        for number in range(len(invoices), pages):
            pdf.drawString(60, 760, f"Appendix page {number + 1}: supporting documentation and delivery records.")
            pdf.showPage()
    pdf.save()


def image_for(data, low_quality=False, size=31):
    font_location = next((path for path in FONT_PATHS if Path(path).is_file()), None)
    font = ImageFont.truetype(font_location, size) if font_location else ImageFont.load_default(size=size)
    scale = size / 31
    image = Image.new("RGB", (round(1000 * scale), round(640 * scale)), "#e4e4e4" if low_quality else "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines(data)):
        draw.text((round(54 * scale), round((43 + index * 52) * scale)), line,
                  fill="#292929" if low_quality else "#191919", font=font)
    return image


def degraded_scan(data):
    """Small text, a slight skew and deterministic speckle noise, saved later as a low-quality JPEG."""
    image = image_for(data, low_quality=True, size=21).rotate(1.5, expand=True, fillcolor="#e4e4e4")
    pixels = image.load()
    seed = 7
    for _ in range(image.width * image.height // 40):
        seed = (seed * 1103515245 + 12345) % 2**31
        x, y = seed % image.width, (seed // image.width) % image.height
        pixels[x, y] = (90, 90, 90) if seed % 3 else (250, 250, 250)
    return image


def spreadsheet_row(data):
    return [data[key] for key in list(data)[:8]] + list(data["line_items"][0].values())


def make(root, long_pdf=False, formats=True):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    cases = []
    cross = invoice(101, description="Freight handling")
    pdf = root / "Freight-operations.pdf"
    digital_pdf(pdf, [cross, invoice(102)], 1000 if long_pdf else None)
    cases.append(Case(pdf, [cross, invoice(102)]))
    csv_file = root / "March-invoice-register.csv"
    with csv_file.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELD_HEADERS + ITEM_HEADERS)
        writer.writerow(spreadsheet_row({**cross, "total": "120.00"}))
        writer.writerow(spreadsheet_row(invoice(103, "90.00", "Maintenance service")))
    cases.append(Case(csv_file, [{**cross, "total": "120.00"}, invoice(103, "90.00", "Maintenance service")]))
    if not formats:
        return cases
    xlsx = root / "Accounts-Q1.xlsx"
    book = Workbook()
    book.active.title = "January"
    for sheet, data in [(book.active, invoice(104)), (book.create_sheet("February"), invoice(105))]:
        sheet.append(FIELD_HEADERS + ITEM_HEADERS)
        sheet.append(spreadsheet_row(data))
    book.save(xlsx)
    cases.append(Case(xlsx, [invoice(104), invoice(105)]))
    xls = root / "Legacy-ledger.xls"
    original = xlwt.Workbook()
    sheet = original.add_sheet("March")
    for row, values in enumerate((FIELD_HEADERS + ITEM_HEADERS, spreadsheet_row(invoice(106)))):
        for column, value in enumerate(values):
            sheet.write(row, column, value)
    original.save(str(xls))
    cases.append(Case(xls, [invoice(106)]))
    for index, extension in enumerate(("png", "jpg", "tiff"), 107):
        data = invoice(index)
        path = root / f"Invoice-scan-{index}.{extension}"
        image_for(data, low_quality=extension == "jpg").save(path)
        cases.append(Case(path, [data]))
    scan_pdf = root / "Scanned-receivable.pdf"
    pdf = Canvas(str(scan_pdf), invariant=True)
    for number in (110, 111):
        pdf.drawImage(ImageReader(image_for(invoice(number))), 20, 347, width=560, height=360)
        pdf.showPage()
    pdf.save()
    cases.append(Case(scan_pdf, [invoice(110), invoice(111)]))
    varied = root / "Varied-layout.pdf"
    digital_pdf(varied, [invoice(120)], layout=varied_lines)
    cases.append(Case(varied, [invoice(120)]))
    degraded = root / "Degraded-scan-121.jpg"
    degraded_scan(invoice(121)).save(degraded, quality=35)
    cases.append(Case(degraded, [invoice(121)]))
    register = root / "Multi-row-register.csv"
    grouped = invoice(130)
    grouped["line_items"] = [{"description": "Laptop stand", "quantity": "1", "unit_price": "60.00", "amount": "60.00"},
                             {"description": "Cable kit", "quantity": "2", "unit_price": "20.00", "amount": "40.00"}]
    with register.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELD_HEADERS + ITEM_HEADERS)
        writer.writerow([grouped[key] for key in list(grouped)[:8]] + list(grouped["line_items"][0].values()))
        writer.writerow([""] * 8 + list(grouped["line_items"][1].values()))
        writer.writerow(["Total", "", "", "", "100.00", "10.00", "110.00", "", "", "", "", ""])
    cases.append(Case(register, [grouped]))
    corrupt = root / "Unreadable.pdf"
    corrupt.write_bytes(b"%PDF-1.7\nCorrupted synthetic PDF fixture\n")
    cases.append(Case(corrupt, [], True))
    return cases


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    for case in make(args.directory):
        print(case.path)
