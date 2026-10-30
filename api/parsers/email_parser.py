from dataclasses import dataclass
import mailparser


@dataclass
class ParsedEmail:
    message_id: str
    sender: str
    recipients: list[str]
    subject: str
    date: str
    body: str
    thread_id: str


def parse_email(path: str) -> ParsedEmail:
    mail = mailparser.parse_from_file(path)
    sender = mail.from_[0][1] if mail.from_ else ""
    recipients = [r[1] for r in (mail.to or [])]
    thread_id = mail.headers.get("In-Reply-To", mail.message_id or "")
    return ParsedEmail(
        message_id=mail.message_id or "",
        sender=sender,
        recipients=recipients,
        subject=mail.subject or "",
        date=str(mail.date) if mail.date else "",
        body=mail.body or "",
        thread_id=thread_id,
    )
