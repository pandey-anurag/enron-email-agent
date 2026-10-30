"""Generates synthetic logistics .eml files referencing real order IDs and file names."""
import uuid
import random
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path

from db.database import get_connection

OUTPUT_DIR = Path("data/emails")

TEMPLATES = [
    {
        "subject": "Re: Shipment Update — Order #{order_id}",
        "body": (
            "Hi {recipient_name},\n\n"
            "Following up on order #{order_id} for customer {customer}. "
            "The shipment via {shipper} has a delay of {delay} days.\n"
            "Please find invoice {invoice} attached for your records.\n\n"
            "Could you confirm the revised ETA?\n\n"
            "Best regards,\n{sender_name}"
        ),
    },
    {
        "subject": "Invoice Query — {invoice}",
        "body": (
            "Hello,\n\n"
            "I'm writing regarding invoice {invoice} for order #{order_id}.\n"
            "There appears to be a discrepancy in the freight charges.\n\n"
            "The shipment via {shipper} shows {delay} extra days in transit. "
            "Could you review and confirm the charges?\n\n"
            "Thanks,\n{sender_name}"
        ),
    },
    {
        "subject": "Urgent: Order #{order_id} — Documentation Missing",
        "body": (
            "Team,\n\n"
            "We're missing shipping documentation for order #{order_id}.\n"
            "The carrier {shipper} is requesting the Bill of Lading before release.\n"
            "Please send {invoice} and any related customs paperwork ASAP.\n\n"
            "Regards,\n{sender_name}"
        ),
    },
]

NAMES = [
    "Anna Schulz", "Marcus Weber", "Lisa Hoffmann",
    "Tom Fischer", "Sarah Müller", "Klaus Bauer",
]
DOMAINS = ["freightflow.de", "freightflow-gmbh.com", "ff-logistics.eu"]


def generate(count: int = 200):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    conn = get_connection()
    orders = conn.execute("SELECT order_id, customer_id FROM orders LIMIT 200").fetchall()
    shippers = conn.execute("SELECT company_name FROM shippers").fetchall()
    files = conn.execute("SELECT name FROM files WHERE type = 'pdf' LIMIT 100").fetchall()
    conn.close()

    if not orders:
        print("⚠  No orders in DB — run db/seed.py first")
        return

    shippers = shippers or [("FastFreight GmbH",)]
    files = files or [("INV-SAMPLE.pdf",)]

    base_date = datetime(2024, 1, 1)

    for i in range(count):
        order = random.choice(orders)
        template = random.choice(TEMPLATES)
        sender = random.choice(NAMES)
        recipient = random.choice(NAMES)
        shipper = random.choice(shippers)[0]
        invoice = random.choice(files)[0]
        delay = random.randint(1, 14)

        subject = template["subject"].format(order_id=order[0], invoice=invoice)
        body = template["body"].format(
            order_id=order[0],
            customer=order[1] or "UNKNOWN",
            shipper=shipper,
            delay=delay,
            invoice=invoice,
            sender_name=sender,
            recipient_name=recipient,
        )

        msg = MIMEMultipart()
        sender_email = sender.lower().replace(" ", ".") + "@" + random.choice(DOMAINS)
        msg["From"] = f"{sender} <{sender_email}>"
        msg["To"] = "logistics@freightflow.de"
        msg["Subject"] = subject
        msg["Date"] = (base_date + timedelta(days=i % 365)).strftime("%a, %d %b %Y %H:%M:%S +0000")
        msg["Message-ID"] = f"<{uuid.uuid4()}@freightflow.de>"
        msg.attach(MIMEText(body, "plain"))

        (OUTPUT_DIR / f"email_{i:04d}.eml").write_text(msg.as_string())

    print(f"✓ Generated {count} emails in {OUTPUT_DIR}")


if __name__ == "__main__":
    generate(count=200)
