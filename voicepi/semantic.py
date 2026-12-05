from __future__ import annotations

import functools
import json
import math
import os
import struct
import urllib.parse
import urllib.request

DIMENSION = 256
VECTOR = struct.Struct("<" + "f" * DIMENSION)


class EmbeddingsUnavailable(RuntimeError):
    pass


class Embeddings:
    def __init__(self, endpoint: str, model: str):
        parsed = urllib.parse.urlsplit(endpoint)
        if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1"}
                or parsed.username or parsed.password or parsed.path not in {"", "/"}
                or parsed.query or parsed.fragment):
            raise ValueError("Embedding endpoint must be loopback HTTP")
        self.endpoint = endpoint.rstrip("/") + "/api/embed"
        self.model = model
        self.query = functools.lru_cache(maxsize=150)(self.query)

    @classmethod
    def from_env(cls):
        endpoint = os.getenv("VOICEPI_EMBED_URL", "")
        return cls(endpoint, os.getenv("VOICEPI_EMBED_MODEL", "nomic-embed-text:v1.5")) if endpoint else None

    def _request(self, texts, timeout):
        request = urllib.request.Request(
            self.endpoint, json.dumps({
                "model": self.model, "input": texts, "keep_alive": "15m", "truncate": True,
            }).encode(), {"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(3_000_001)
            if len(raw) > 3_000_000:
                raise EmbeddingsUnavailable("Embedding response exceeds the size limit")
            result = json.loads(raw)["embeddings"]
            if len(result) != len(texts):
                raise EmbeddingsUnavailable("Embedding service did not return all vectors")
            return [unit(values) for values in result]
        except (OSError, ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
            raise EmbeddingsUnavailable("Local embeddings are unavailable") from exc

    def documents(self, texts):
        return self._request(["search_document: " + value[:4300] for value in texts], 30)

    def query(self, text):
        return self._request(["search_query: " + text[:1000]], 4)[0]


def unit(values):
    if not isinstance(values, list) or len(values) < DIMENSION:
        raise EmbeddingsUnavailable("Embedding dimensions are incompatible")
    short = [float(value) for value in values[:DIMENSION]]
    norm = math.sqrt(sum(value * value for value in short))
    if not math.isfinite(norm) or norm <= 0:
        raise EmbeddingsUnavailable("Embedding service returned an invalid vector")
    return tuple(value / norm for value in short)


def similarity(query, data):
    return sum(a * b for a, b in zip(query, VECTOR.unpack(data)))
