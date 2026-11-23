"""Redact tool payloads before writing their restricted trace previews."""

import json
import math
import re
from collections.abc import Sequence

from pydantic import JsonValue

EMAIL = re.compile(
    r"""(?:"[^"\r\n]+"|([\w.!#$%&'*+/=?^`{|}~-])[\w.!#$%&'*+/=?^`{|}~-]*)@([\w.-]+)"""
)
CREDENTIAL = re.compile(r"\b(?:Bearer\s+[^\s,;\"']+|(?:AIza|gsk_|sk-|tvly-)[a-z0-9_-]{6,})", re.I)
SECRET_FIELDS = {
    "apikey",
    "authorization",
    "cookie",
    "setcookie",
    "password",
    "secret",
    "token",
    "body",
}
QUERY_SECRET = re.compile(
    r"([?&](?:api[_-]?key|access[_-]?token|token|password|secret)=)[^&#\s]*", re.I
)
URL_AUTH = re.compile(r"(https?://)[^/@\s]+:[^/@\s]*@", re.I)
TRACE_LIMIT = 4_000


def safe_trace(value: object, secrets: Sequence[str] = ()) -> JsonValue:
    def mask(text: str) -> str:
        for secret in secrets:
            if secret:
                text = text.replace(secret, "***")
        text = QUERY_SECRET.sub(r"\1***", URL_AUTH.sub(r"\1***@", text))
        return EMAIL.sub(
            lambda match: f"{match[1] or ''}***@{match[2]}", CREDENTIAL.sub("***", text)
        )

    def clean(item: object, depth: int) -> JsonValue:
        if depth > 20:
            return "[depth limit]"
        if item is None or isinstance(item, (bool, int)):
            if isinstance(item, int) and item.bit_length() > 8_192:
                return "[large number]"
            return item
        if isinstance(item, float):
            return item if math.isfinite(item) else None
        if isinstance(item, str):
            return mask(item)
        if isinstance(item, dict):
            return {
                mask(key): "***"
                if re.sub(r"[^a-z]", "", key.lower()) in SECRET_FIELDS
                else clean(member, depth + 1)
                for key, member in item.items()
                if isinstance(key, str)
            }
        if isinstance(item, (list, tuple)):
            return [clean(member, depth + 1) for member in item]
        return "[unserializable]"

    redacted = clean(value, 0)
    encoded = json.dumps(redacted, ensure_ascii=True)
    if len(encoded) <= TRACE_LIMIT:
        return redacted
    preview = encoded[:TRACE_LIMIT]
    while len(json.dumps({"preview": preview, "truncated": True})) > TRACE_LIMIT:
        preview = preview[: len(preview) * 3 // 4]
    return {"preview": preview, "truncated": True}
