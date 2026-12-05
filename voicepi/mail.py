"""Optional read-only Gmail discovery constrained to an explicitly enabled turn."""
from __future__ import annotations

import email
import imaplib
import os
import re
import ssl
from contextlib import contextmanager
from email import policy
from email.message import EmailMessage
from html import unescape

HTTPS_LINK = re.compile(r'https://[^\s<>"\x27]+', re.I)

from .extract import InputError, visible_html

MAX_MESSAGE = 12 * 1024 * 1024


def configured():
    return bool(os.getenv("VOICEPI_GMAIL_ACCOUNT") and os.getenv("VOICEPI_GMAIL_APP_PASSWORD"))


@contextmanager
def inbox():
    if not configured():
        raise InputError("A read-only Gmail connection is not configured")
    session = imaplib.IMAP4_SSL("imap.gmail.com", 993, ssl_context=ssl.create_default_context(), timeout=12)
    try:
        session.login(os.environ["VOICEPI_GMAIL_ACCOUNT"], os.environ["VOICEPI_GMAIL_APP_PASSWORD"])
        status, _ = session.select("INBOX", readonly=True)
        if status != "OK":
            raise InputError("Gmail inbox is unavailable")
        yield session
    finally:
        try:
            session.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def _payload(items):
    for item in items:
        if isinstance(item, tuple) and isinstance(item[1], bytes):
            return item[1]
    raise InputError("Gmail did not return the selected message")


def search_subject(subject: str):
    if not subject.isascii() or len(subject) > 160 or any(ord(char) < 32 for char in subject):
        raise InputError("Use an exact bounded ASCII subject phrase")
    phrase = '"' + subject.replace("\\", "\\\\").replace('"', '\\"') + '"'
    with inbox() as session:
        stamp = session.response("UIDVALIDITY")[1][0]
        tag, data = session.uid("SEARCH", None, "HEADER", "SUBJECT", phrase)
        if tag != "OK":
            raise InputError("Gmail search failed")
        uids = [uid for uid in data[0].split() if uid.isdigit()][-6:]
        found = []
        for uid in reversed(uids):
            tag, raw = session.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (SUBJECT FROM DATE MESSAGE-ID)])")
            if tag != "OK":
                continue
            headers = email.message_from_bytes(_payload(raw), policy=policy.default)
            found.append({
                "uid": uid.decode("ascii"), "uid_validity": stamp.decode("ascii"),
                **{field.lower(): str(headers.get(field, ""))[:300]
                   for field in ("Subject", "From", "Date", "Message-ID")},
            })
        return found


def get_message(uid: str, stamp: str) -> tuple[EmailMessage, bytes]:
    if not uid.isdecimal() or not stamp.isdecimal():
        raise InputError("Invalid selected message")
    with inbox() as session:
        current = session.response("UIDVALIDITY")[1][0]
        if current.decode("ascii") != stamp:
            raise InputError("Gmail folder identity changed")
        tag, metadata = session.uid("FETCH", uid, "(RFC822.SIZE)")
        size = re.search(rb"RFC822.SIZE (\d+)", b" ".join(item for item in metadata if isinstance(item, bytes)))
        if tag != "OK" or not size or int(size[1]) > MAX_MESSAGE:
            raise InputError("Message is unavailable or exceeds the size limit")
        tag, contents = session.uid("FETCH", uid, "(BODY.PEEK[])")
        if tag != "OK":
            raise InputError("Gmail message read failed")
        raw = _payload(contents)
        if len(raw) != int(size[1]):
            raise InputError("Gmail returned an incomplete message")
    return email.message_from_bytes(raw, policy=policy.default), raw


def contents(message: EmailMessage):
    part = message.get_body(preferencelist=("plain", "html"))
    if not part:
        return ""
    value = part.get_content()
    if not isinstance(value, str):
        return ""
    return visible_html(value.encode()) if part.get_content_type() == "text/html" else value


def public_links(message: EmailMessage):
    links = []
    for preference in ("plain", "html"):
        part = message.get_body(preferencelist=(preference,))
        value = part.get_content() if part else None
        if isinstance(value, str):
            links.extend(match.rstrip(".,;)]}") for match in HTTPS_LINK.findall(unescape(value)))
    return list(dict.fromkeys(link for link in links if len(link) <= 2500))[:20]


def attachments(message: EmailMessage):
    for part in message.iter_attachments():
        if name := part.get_filename():
            yield name, part
