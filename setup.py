#!/usr/bin/env python3
"""
Downloads all real datasets into /data/.
Run once: python setup.py

Kaggle datasets require ~/.kaggle/kaggle.json with your API token.
MIDD and OEC require manual download (see instructions printed below).
"""
import subprocess
import sys
from pathlib import Path
import httpx

DATA = Path("data")


def ensure_dirs():
    for d in ("emails", "documents", "spreadsheets", "chats"):
        (DATA / d).mkdir(parents=True, exist_ok=True)


def run(cmd: list[str]):
    print(f"→ {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def download_northwind():
    """Northwind Traders ERP data — orders, customers, suppliers, shippers."""
    print("\n[1/5] Downloading Northwind dataset (Kaggle)...")
    run([
        "kaggle", "datasets", "download",
        "-d", "cleveranjosqlik/csv-northwind-database",
        "--unzip", "-p", str(DATA / "spreadsheets"),
    ])
    print("✓ Northwind downloaded to data/spreadsheets/")


def download_dataco():
    """DataCo supply chain — shipment tracking, delays, routes."""
    print("\n[2/5] Downloading DataCo supply chain dataset (Kaggle)...")
    run([
        "kaggle", "datasets", "download",
        "-d", "shashwatwork/dataco-smart-supply-chain-for-big-data-analysis",
        "--unzip", "-p", str(DATA / "spreadsheets"),
    ])
    print("✓ DataCo downloaded to data/spreadsheets/")


def download_bitext():
    """Bitext customer support chat logs."""
    print("\n[3/5] Downloading Bitext support dataset (GitHub)...")
    url = (
        "https://raw.githubusercontent.com/bitext/"
        "customer-support-llm-chatbot-training-dataset/main/"
        "data/bitext-customer-support-llm-chatbot-training-dataset.csv"
    )
    r = httpx.get(url, follow_redirects=True, timeout=60)
    r.raise_for_status()
    out = DATA / "chats" / "bitext_support.csv"
    out.write_bytes(r.content)
    print(f"✓ Bitext downloaded to {out}")


def prompt_midd():
    """MIDD Invoice PDFs — 630 real multi-layout invoice PDFs."""
    print("\n[4/5] MIDD Invoice PDFs (manual step required)")
    print("  1. Go to: https://www.mdpi.com/2306-5729/6/7/78")
    print("  2. Click 'Supplementary Materials' → download the dataset ZIP")
    print("  3. Extract all PDFs into: data/documents/")
    print("  ⚠  Skipping automated download — complete this step manually.\n")


def prompt_oec():
    """OEC Bill of Lading — requires account registration."""
    print("\n[5/5] OEC Bill of Lading (manual step required)")
    print("  1. Go to: https://oec.world/en/resources/bulk-download/bill-of-lading")
    print("  2. Create a free account and download the CSV export")
    print("  3. Save it as: data/documents/oec_bills_of_lading.csv")
    print("  ⚠  Skipping automated download — complete this step manually.\n")


if __name__ == "__main__":
    ensure_dirs()
    try:
        download_northwind()
        download_dataco()
        download_bitext()
        prompt_midd()
        prompt_oec()
        print("✓ Setup complete. Next: python db/seed.py")
    except subprocess.CalledProcessError as e:
        print(f"\n✗ Download failed: {e}")
        print("  Make sure ~/.kaggle/kaggle.json exists and is valid.")
        sys.exit(1)
