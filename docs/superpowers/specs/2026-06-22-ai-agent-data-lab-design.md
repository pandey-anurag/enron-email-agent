# AI Agent Local Data Lab — Design Spec
**Date:** 2026-06-22
**Status:** Approved

## Goal

Build a local development environment that simulates a real B2B logistics company's data. The data layer is realistic, messy, and internally coherent — so agents built against it are battle-tested against real-world conditions. This is milestone 1: data layer + REST API + MCP server. Agents come in the next phase.

---

## Simulated Company

**FreightFlow GmbH** — an 80-person B2B freight and logistics company managing shipments, suppliers, warehouses, and carriers across Europe.

The company profile is the context that makes data coherent: emails reference real order IDs, documents reference real shipment records, chats reference real delivery issues.

---

## Data Sources (All Real, Publicly Downloadable)

No fake/generated data for documents and structured records. Emails are the only synthetic layer — generated to reference real document IDs and order numbers from the real datasets.

| Data Type | Source | Format | Where |
|-----------|--------|--------|-------|
| Orders, customers, products, suppliers | Northwind Traders dataset (ERP backbone) | CSV → SQLite | Maven Analytics / Kaggle |
| Shipment tracking, delays, routes | DataCo Smart Supply Chain (logistics ops layer) | CSV → SQLite | Kaggle / Mendeley |
| Invoice PDFs | MIDD (Multi-Layout Invoice Document Dataset) | PDF | MDPI open data |
| Bill of lading PDFs | OEC / US Customs bulk download | CSV + PDF | oec.world |
| Customer support chats | Bitext customer support dataset | JSON | GitHub / Kaggle |
| Emails | Synthetic logistics emails | .eml | Generated (reference real IDs) |

### Why synthetic emails

No public dataset exists with logistics emails + their referenced documents from the same company. The Enron corpus (the closest real option) is energy trading domain and its attachment version is 100+ GB. Synthetic emails are the only practical path to a coherent email → document chain. Email prose is generated; the order IDs, document filenames, and supplier names they reference are all real.

---

## Data Directory Layout

```
/data/
  emails/           ← .eml files organized into threads
  documents/        ← MIDD invoice PDFs + OEC bill of lading PDFs
  spreadsheets/     ← Northwind + DataCo as .xlsx files
  chats/            ← Bitext support logs as .json

metadata.db         ← SQLite: file index + ERP tables
```

### SQLite Tables

- `files` — index of every file: id, name, type, path, date, size, tags, parsed_text (populated on first read)
- `orders` — from Northwind (order_id, customer, date, status, shipper)
- `order_details` — line items per order (product, quantity, price)
- `products` — product catalog
- `suppliers` — supplier records
- `customers` — customer records
- `shippers` — carrier/shipper records
- `shipments` — from DataCo (shipment_id, origin, destination, carrier_name, status, delay_days). Links to Northwind `shippers` via carrier_name — loose coupling by design, mirrors how real systems integrate across data sources.
- `bills_of_lading` — from OEC (bol_id, shipper, consignee, cargo, port_of_lading, port_of_unlading, weight)
- `email_index` — per-email record: id, sender, recipients, subject, date, thread_id, referenced_order_ids, referenced_file_ids
- `chat_threads` — per-thread: id, participants, topic, message_count, date_range

---

## Setup Script

One command: `python setup.py`

Responsibilities:
1. Download Northwind CSV files (Maven Analytics)
2. Download DataCo CSV (Kaggle API or direct URL)
3. Download MIDD invoice PDFs
4. Download OEC bill of lading data
5. Download Bitext chat JSON
6. Organize all files into `/data/` subdirectories
7. Seed `metadata.db` with all SQLite tables from downloaded CSVs
8. Generate synthetic `.eml` files that reference real order IDs and document filenames from the seeded DB

---

## REST API — FastAPI (port 8000)

Single FastAPI server. All file parsing happens server-side on first read, parsed text stored in `files.parsed_text` column in SQLite so it persists across restarts. Re-parsed only if the source file changes.

**Parsers used:**
- PDF → PyMuPDF
- Excel/CSV → openpyxl
- PPTX → python-pptx
- .eml → mailparser
- JSON → stdlib

### Endpoints

```
# Files
GET  /files                        list all files (id, name, type, date, size)
GET  /files/{id}                   parsed text content of file
GET  /files/search?q={query}       keyword search across all parsed text

# Emails
GET  /emails                       paginated list (sender, subject, date, thread_id)
GET  /emails/{id}                  full email: headers + body + referenced_orders + referenced_files
GET  /emails/search?q={query}      search by subject / sender / body

# Chats
GET  /chats                        list all threads (topic, participants, message_count)
GET  /chats/{id}                   full thread with messages in order

# Structured Data
GET  /db/orders                    filterable by status, date, customer, shipper
GET  /db/orders/{id}               single order with line items
GET  /db/shipments                 filterable by carrier, origin, destination, status
GET  /db/shipments/{id}            single shipment with linked order and BOL
GET  /db/suppliers                 supplier list with contract refs
GET  /db/carriers                  carrier list
GET  /db/bills-of-lading           filterable by port, cargo, shipper
GET  /db/bills-of-lading/{id}      single BOL with linked file
```

All responses are JSON. Pagination on list endpoints (`?page=&limit=`).

---

## MCP Server (port 8001)

Thin wrapper. Zero business logic. Each tool = one HTTP call to FastAPI.

```
tool: list_files          → GET /files
tool: read_file           → GET /files/{id}
tool: search_files        → GET /files/search?q=...
tool: list_emails         → GET /emails
tool: read_email          → GET /emails/{id}
tool: search_emails       → GET /emails/search?q=...
tool: list_chats          → GET /chats
tool: read_chat           → GET /chats/{id}
tool: query_orders        → GET /db/orders
tool: query_shipments     → GET /db/shipments
tool: query_bills         → GET /db/bills-of-lading
```

---

## End-to-End Agent Chain

```
MCP: list_emails
  → email re: "Order NW-10248 — BOL issue"

MCP: read_email {id}
  → body: "BOL INV-2847.pdf shows wrong consignee. See order."

MCP: search_files {q: "INV-2847"}
  → returns file record for INV-2847.pdf

MCP: read_file {id}
  → parsed text of that invoice PDF

MCP: query_orders {id: "NW-10248"}
  → structured order record: customer, shipper, line items, shipment_id

MCP: query_shipments {id: ...}
  → shipment status, carrier, estimated delivery
```

---

## Stack

| Component | Technology |
|-----------|-----------|
| Language | Python 3.11+ |
| REST API | FastAPI + uvicorn |
| MCP server | mcp Python SDK |
| Database | SQLite (via sqlite3 stdlib) |
| PDF parsing | PyMuPDF (fitz) |
| Excel parsing | openpyxl |
| PPTX parsing | python-pptx |
| Email parsing | mailparser |
| Data download | httpx + kaggle CLI |

---

## What This Is NOT (Milestone 1 Scope)

- No vector embeddings / RAG (added in milestone 2 when building Q&A agent)
- No authentication on the API
- No agent code — just the data layer and servers
- No cloud deployment — local only
- No UI — curl/Postman + Claude Desktop for testing
