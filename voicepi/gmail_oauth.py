"""Google desktop OAuth and the read-only Gmail API used by VoicePi."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import stat
import tempfile
import threading
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlencode

from .extract import InputError
from .mail import MAX_MESSAGE

READONLY = "https://www.googleapis.com/auth/gmail.readonly"
TOKEN_HOST = "oauth2.googleapis.com"
GMAIL_HOST = "gmail.googleapis.com"
API = "/gmail/v1/users/me/"
HEADERS = ("Subject", "From", "Date", "Message-ID")


def google_json(host, path, *, form=None, token=None, limit=256_000, allow_empty=False):
    request = http.client.HTTPSConnection(host, timeout=12)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        request.request("POST" if form is not None else "GET", path,
                        body=urlencode(form) if form is not None else None, headers=headers)
        response = request.getresponse()
        if allow_empty and response.status == 204:
            return {}
        if response.status != 200:
            service = "Google authorization" if host == TOKEN_HOST else "Gmail API"
            raise InputError(f"{service} returned HTTP {response.status}. Check the Gmail connection in setup.")
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise InputError("Gmail response exceeded the size limit")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise InputError("Google returned an invalid response")
        return value
    except (OSError, http.client.HTTPException, ValueError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError("Google did not return a readable response") from None
    finally:
        request.close()


def private_json(path, service="Gmail"):
    if path.parent.is_symlink() or path.is_symlink():
        raise InputError(f"{service} setup directory must be private")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return {}
    except OSError:
        raise InputError(f"{service} credential file is unavailable") from None
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_size > 16_384 or info.st_nlink != 1
                or (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
            raise InputError(f"{service} credential file must be a private file owned by VoicePi’s user")
        try:
            value = json.loads(source.read(16_385))
        except (UnicodeError, ValueError):
            raise InputError(f"{service} credential file is invalid") from None
        if not isinstance(value, dict):
            raise InputError(f"{service} credential file is invalid")
        return value


class GmailOAuth:
    def __init__(self, directory: Path):
        self.directory = directory
        self.lock = threading.Lock()
        self.access = None

    def client(self):
        value = private_json(self.directory / "client.json")
        if not value:
            return {}
        identifier, secret = value.get("client_id"), value.get("client_secret")
        if (not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", identifier)
                or not isinstance(secret, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,256}", secret)):
            raise InputError("Gmail desktop client configuration is invalid")
        return {"client_id": identifier, "client_secret": secret}

    def _saved(self):
        value = private_json(self.directory / "token.json")
        if not value:
            return {}
        if (value.get("scope") != READONLY or not self._valid_token(value.get("refresh_token"))
                or not isinstance(value.get("account"), str) or not value["account"]):
            raise InputError("VoicePi needs a fresh Gmail read-only authorization")
        return value

    def connected(self):
        try:
            return bool(self._saved())
        except InputError:
            return False

    @staticmethod
    def _valid_token(value):
        return isinstance(value, str) and 1 <= len(value) <= 4096 and value.isascii() and not any(c.isspace() for c in value)

    def _store(self, value):
        fd, temporary = tempfile.mkstemp(prefix=".gmail-", dir=self.directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as target:
                json.dump(value, target)
            os.replace(temporary, self.directory / "token.json")
        finally:
            Path(temporary).unlink(missing_ok=True)

    def authorization(self, redirect, state, verifier):
        client = self.client()
        if not client:
            raise InputError("The Google desktop OAuth client has not been installed on this Pi")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": READONLY,
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline",
            "prompt": "consent select_account",
        })

    def _exchange(self, form):
        value = google_json(TOKEN_HOST, "/token", form={**self.client(), **form})
        token = value.get("access_token")
        scopes = value.get("scope", READONLY if form["grant_type"] == "refresh_token" else "")
        if not isinstance(scopes, str) or set(scopes.split()) != {READONLY} or not self._valid_token(token):
            raise InputError("Google did not return a scope limited to Gmail read access")
        lifetime = value.get("expires_in", 0)
        if type(lifetime) is not int or lifetime <= 0:
            raise InputError("Google returned an invalid Gmail token lifetime")
        return value, token, time.monotonic() + lifetime

    def finish(self, code, redirect, verifier):
        with self.lock:
            value, access, expiry = self._exchange({"grant_type": "authorization_code", "code": code,
                "redirect_uri": redirect, "code_verifier": verifier})
            refresh = value.get("refresh_token")
            if not self._valid_token(refresh):
                raise InputError("Google did not return an offline Gmail authorization")
            profile = google_json(GMAIL_HOST, API + "profile?fields=emailAddress", token=access)
            account = profile.get("emailAddress")
            if not isinstance(account, str) or len(account) > 254 or "@" not in account:
                raise InputError("Gmail did not verify an account for this authorization")
            self._store({"scope": READONLY, "refresh_token": refresh, "account": account})
            self.access = refresh, access, expiry

    def _credentials(self):
        with self.lock:
            saved = self._saved()
            if not saved:
                raise InputError("A Gmail read-only connection is not configured")
            refresh = saved["refresh_token"]
            if not self.access or self.access[0] != refresh or self.access[2] <= time.monotonic() + 60:
                _, access, expiry = self._exchange({"grant_type": "refresh_token", "refresh_token": refresh})
                self.access = refresh, access, expiry
            binding = hashlib.sha256(saved["account"].casefold().encode()).hexdigest()
            return self.access[1], binding

    def search_subject(self, subject):
        if not subject or any(ord(char) < 32 for char in subject):
            raise InputError("Use a single bounded subject phrase")
        if any(char in subject for char in ('"', "\\", "{", "}")):
            raise InputError("Use a subject phrase without quotes, braces or backslashes")
        token, binding = self._credentials()
        query = urlencode({"labelIds": "INBOX", "q": f'subject:"{subject}"', "maxResults": 6, "fields": "messages(id)"})
        result = google_json(GMAIL_HOST, API + "messages?" + query, token=token, allow_empty=True)
        found = []
        for row in result.get("messages", [])[:6]:
            uid = row.get("id", "")
            if not self._message_id(uid):
                continue
            query = urlencode([("format", "metadata"), ("fields", "payload(headers)")]
                              + [("metadataHeaders", field) for field in HEADERS])
            message = google_json(GMAIL_HOST, API + f"messages/{uid}?" + query, token=token)
            headers = {item["name"].lower(): item["value"][:300] for item in message.get("payload", {}).get("headers", [])}
            if subject.casefold() not in headers.get("subject", "").casefold():
                continue
            found.append({"uid": uid, "uid_validity": binding, **{field.lower(): headers.get(field.lower(), "") for field in HEADERS}})
        return found

    @staticmethod
    def _message_id(uid):
        return isinstance(uid, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", uid))

    def get_message(self, uid, binding):
        if not self._message_id(uid):
            raise InputError("Invalid selected Gmail message")
        token, current = self._credentials()
        if not secrets.compare_digest(binding, current):
            raise InputError("The Gmail account changed. Search for the message again.")
        data = google_json(GMAIL_HOST, API + f"messages/{uid}?format=raw&fields=raw", token=token,
                           limit=(MAX_MESSAGE * 4 // 3) + 4096)
        encoded = data.get("raw", "")
        if not isinstance(encoded, str) or not encoded:
            raise InputError("Gmail did not return the selected message")
        try:
            raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        except (ValueError, UnicodeError):
            raise InputError("Gmail did not return a readable message") from None
        if not raw or len(raw) > MAX_MESSAGE:
            raise InputError("Gmail message is unavailable or exceeds the size limit")
        return BytesParser(policy=policy.default).parsebytes(raw), raw
