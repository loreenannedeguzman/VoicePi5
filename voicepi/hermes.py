from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque


class BackendError(RuntimeError):
    pass


class Interrupted(BackendError):
    pass


class InvalidModelOutput(BackendError):
    pass


class ProviderBudget:
    def __init__(self, capacity: int, window: float = 60):
        self.capacity = capacity
        self.window = window
        self.entries: deque[tuple[float, int]] = deque()
        self.lock = threading.Lock()

    def reserve(self, units, deadline, stop, on_event=None):
        units = min(units, self.capacity)
        reported = False
        while True:
            if stop is not None and stop.is_set():
                raise Interrupted("Request was stopped")
            now = time.monotonic()
            with self.lock:
                while self.entries and now - self.entries[0][0] >= self.window:
                    self.entries.popleft()
                if sum(count for _, count in self.entries) + units <= self.capacity:
                    self.entries.append((now, units))
                    return
                wait = max(.02, self.entries[0][0] + self.window - now)
            if now + wait >= deadline:
                raise BackendError("No provider capacity became available before the answer deadline")
            if not reported and on_event:
                on_event("waiting_provider")
                reported = True
            if stop is not None:
                stop.wait(min(wait, .8))
            else:
                time.sleep(min(wait, .8))


class Hermes:
    def __init__(self, url: str | None = None, key: str | None = None):
        self.url = (url or os.getenv("VOICEPI_HERMES_URL", "http://127.0.0.1:8647")).rstrip("/")
        endpoint = urllib.parse.urlsplit(self.url)
        if endpoint.scheme not in {"http", "https"} or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("VoicePi requires a local Hermes gateway")
        self.key = key or os.environ.get("VOICEPI_HERMES_KEY", "")
        limit = int(os.environ.get("VOICEPI_HERMES_RPM", "12"))
        if limit < 2:
            raise ValueError("VOICEPI_HERMES_RPM must be at least 2")
        self.budget = ProviderBudget(limit)

    def reserve(self, units, deadline, stop, on_event=None):
        self.budget.reserve(units, deadline, stop, on_event)

    def request(self, path, payload=None, *, timeout=7, headers=None):
        if not self.key:
            raise BackendError("Hermes gateway key is not configured")
        request = urllib.request.Request(
            self.url + path,
            json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
            {"Authorization": "Bearer " + self.key, "Content-Type": "application/json",
             **(headers or {})},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(2_000_001)
            if len(body) > 2_000_000:
                raise BackendError("Hermes returned an oversized response")
            return json.loads(body)
        except urllib.error.HTTPError as exc:
            raise BackendError(f"Hermes HTTP {exc.code} for {path.split('/')[2]}") from exc
        except (OSError, ValueError) as exc:
            raise BackendError(f"Hermes is unavailable ({type(exc).__name__})") from exc

    def ask(self, instructions: str, prompt: str, *, timeout: float, stop: threading.Event | None = None,
            on_event=None, images=()) -> str:
        if stop is not None and stop.is_set():
            raise Interrupted("Request was stopped")
        if images:
            return self._image_turn(instructions, prompt, images, timeout, stop)
        deadline = time.monotonic() + timeout
        key = str(uuid.uuid4())
        admitted = self.request(
            "/v1/runs", {"input": prompt, "instructions": instructions},
            timeout=min(8, timeout), headers={"Idempotency-Key": key},
        )
        identity = admitted.get("run_id", "")
        if not isinstance(identity, str) or not identity or not identity.replace("_", "").replace("-", "").isalnum():
            raise BackendError("Hermes did not return a valid run identity")
        path = "/v1/runs/" + identity
        if on_event:
            on_event("started")
        try:
            delay = .24
            while (remaining := deadline - time.monotonic()) > .05:
                if stop is not None and stop.is_set():
                    raise Interrupted("Request was stopped")
                result = self.request(path, timeout=min(5, remaining))
                status = result.get("status")
                if status == "completed":
                    output = result.get("output")
                    if isinstance(output, str) and output.strip():
                        return output
                    raise BackendError("Hermes completed with an empty result")
                if status in {"failed", "cancelled", "interrupted", "unknown",
                              "waiting_for_approval", "waiting_for_clarification"}:
                    raise BackendError(f"Hermes run state was {status}")
                if stop is not None:
                    stop.wait(min(delay, remaining))
                else:
                    time.sleep(min(delay, remaining))
                delay = min(.85, delay * 1.3)
            raise BackendError("Hermes exceeded the answer deadline")
        except BackendError:
            try:
                self.request(path + "/stop", {}, timeout=2)
            except BackendError:
                pass
            raise

    def _image_turn(self, instructions, prompt, images, timeout, stop):
        parts = [{"type": "text", "text": prompt}]
        parts.extend({"type": "image_url", "image_url": {"url": image}} for image in images)
        result = self.request("/v1/chat/completions", {
            "model": "hermes-agent", "stream": False,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": parts}],
        }, timeout=timeout, headers={"Idempotency-Key": str(uuid.uuid4())})
        if stop is not None and stop.is_set():
            raise Interrupted("Request was stopped")
        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, TypeError, IndexError) as exc:
            raise BackendError("Hermes returned malformed vision output") from exc
        if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
            raise BackendError("Hermes vision turn did not complete")
        return content


def object_result(raw: str) -> dict:
    value = raw.strip()
    if value.startswith("```") and value.endswith("```"):
        value = value.split("\n", 1)[-1][:-3].strip()
    try:
        result = json.loads(value)
    except ValueError as exc:
        raise InvalidModelOutput("Hermes did not return the requested JSON") from exc
    if not isinstance(result, dict):
        raise InvalidModelOutput("Hermes returned an invalid result")
    return result
