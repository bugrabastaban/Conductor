"""Redact tool payloads before writing their restricted trace previews."""

import json
import math
import re
from collections.abc import Sequence

from pydantic import JsonValue

EMAIL = re.compile(
    r"""(?:"[^"\r\n]+"|([\w.!#$%&'*+/=?^`{|}~-])[\w.!#$%&'*+/=?^`{|}~-]*)@([\w.-]+)"""
)
CREDENTIAL = re.compile(
    r"\b(?:(?:Bearer|Basic)\s+[^\s,;\"']+|(?:AIza|gsk_|sk-|tvly-|ghp_|github_pat_)[a-z0-9_-]{6,})",
    re.I,
)
SECRET_FIELDS = {
    "apikey",
    "authorization",
    "cookie",
    "setcookie",
    "password",
    "secret",
    "token",
    "body",
    "emailbody",
    "geminiapikey",
    "groqapikey",
    "tavilyapikey",
    "postgrespassword",
    "databaseurl",
    "accesstoken",
    "refreshtoken",
    "clientsecret",
    "privatekey",
    "xapikey",
}
QUERY_SECRET = re.compile(
    r"([?&](?:api[_-]?key|access[_-]?token|token|password|secret)=)[^&#\s]*", re.I
)
URL_AUTH = re.compile(r"([a-z][a-z0-9+.-]*://)[^/@\s]+:[^/@\s]*@", re.I)
SENSITIVE_ASSIGNMENT = re.compile(
    r"""(?<![\w-])["']?(?:authorization|(?:\w+[_-])?api[_-]?key|(?:\w+[_-])?password|"""
    r"""cookie|(?:\w+[_-])?token|(?:\w+[_-])?secret|(?:email[_-]?)?body)["']?\s*[:=]""",
    re.I,
)
JSON_STARTS = re.compile(r"""[\[{"]""")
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

    def clean_string(text: str, depth: int) -> str:
        # Messages, tool arguments and model responses can carry JSON inside a string
        # or a delimited text envelope. Mask the parsed members before rendering.
        parts: list[str] = []
        end = 0
        decoder = json.JSONDecoder()
        scans = 0
        for match in JSON_STARTS.finditer(text):
            offset = match.start()
            if offset < end:
                continue
            scans += 1
            if scans > 128:
                return "[redacted dense serialized content]"
            try:
                decoded, stop = decoder.raw_decode(text, offset)
            except (ValueError, RecursionError):
                continue
            standalone_string = (
                isinstance(decoded, str)
                and (offset == 0 or text[offset - 1] == "\n")
                and not text[stop:].lstrip().startswith(":")
            )
            if not isinstance(decoded, (dict, list)) and not standalone_string:
                continue
            prefix = text[end:offset]
            if SENSITIVE_ASSIGNMENT.search(prefix):
                return "[redacted sensitive text]"
            parts.append(mask(prefix))
            parts.append(json.dumps(clean(decoded, depth + 1), ensure_ascii=True))
            end = stop
        suffix = text[end:]
        if SENSITIVE_ASSIGNMENT.search(suffix):
            return "[redacted sensitive text]"
        parts.append(mask(suffix))
        return "".join(parts)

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
            return clean_string(item, depth)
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

    try:
        redacted = clean(value, 0)
        encoded = json.dumps(redacted, ensure_ascii=True)
    except (ValueError, TypeError, RecursionError):
        return {"redacted": True}
    if len(encoded) <= TRACE_LIMIT:
        return redacted
    preview = encoded[:TRACE_LIMIT]
    while len(json.dumps({"preview": preview, "truncated": True})) > TRACE_LIMIT:
        preview = preview[: len(preview) * 3 // 4]
    return {"preview": preview, "truncated": True}
