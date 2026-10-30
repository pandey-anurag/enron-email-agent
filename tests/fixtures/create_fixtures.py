"""Run once to generate binary fixture files: python tests/fixtures/create_fixtures.py"""
import fitz
import openpyxl
from pathlib import Path

base = Path(__file__).parent

doc = fitz.open()
page = doc.new_page()
page.insert_text((50, 50), "Invoice #INV-001\nAmount: 1500 EUR\nShipper: FastFreight GmbH")
doc.save(str(base / "sample.pdf"))
print("Created sample.pdf")

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Orders"
ws.append(["OrderID", "Customer", "Amount"])
ws.append([10248, "VINET", 440.00])
wb.save(str(base / "sample.xlsx"))
print("Created sample.xlsx")
