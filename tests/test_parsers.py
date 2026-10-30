import pytest
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_pdf_returns_text():
    from api.parsers.pdf import parse_pdf
    text = parse_pdf(str(FIXTURES / "sample.pdf"))
    assert "Invoice" in text
    assert isinstance(text, str)
    assert len(text) > 10


def test_parse_excel_returns_text():
    from api.parsers.excel import parse_excel
    text = parse_excel(str(FIXTURES / "sample.xlsx"))
    assert "Orders" in text or "OrderID" in text
    assert isinstance(text, str)


def test_parse_email_returns_parsed_email():
    from api.parsers.email_parser import parse_email
    result = parse_email(str(FIXTURES / "sample.eml"))
    assert result.sender == "sender@example.com"
    assert result.subject == "Test Email"
    assert "test email body" in result.body.lower()
    assert isinstance(result.recipients, list)


def test_parse_chat_returns_parsed_chat():
    from api.parsers.chat import parse_chat
    result = parse_chat(str(FIXTURES / "sample.json"))
    assert result.thread_id == "thread_001"
    assert result.topic == "delivery_issue"
    assert len(result.messages) == 2
    assert isinstance(result.participants, list)
