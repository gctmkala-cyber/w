from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Tuple


NORMALIZED_PHONE_RE = re.compile(r"[^0-9+]")


@dataclass
class Contact:
    phone: str
    name: str | None = None
    message: str | None = None
    media_path: str | None = None


def normalize_phone(raw: str) -> str | None:
    if not raw:
        return None
    cleaned = NORMALIZED_PHONE_RE.sub("", raw)
    if not cleaned:
        return None
    if cleaned.startswith("8") and len(cleaned) == 11:
        cleaned = "+7" + cleaned[1:]
    elif cleaned.startswith("+"):
        pass
    elif len(cleaned) >= 10:
        cleaned = "+" + cleaned
    else:
        return None
    digits = cleaned[1:] if cleaned.startswith("+") else cleaned
    if not digits.isdigit():
        return None
    return cleaned


def parse_contacts(rows: Iterable[dict]) -> Tuple[List[Contact], List[str]]:
    contacts: List[Contact] = []
    invalid: List[str] = []
    for row in rows:
        raw_phone = row.get("phone") or row.get("Phone")
        normalized = normalize_phone(raw_phone or "")
        if not normalized:
            invalid.append(raw_phone or "")
            continue
        name = row.get("name") or row.get("Name")
        message = row.get("message") or row.get("text") or row.get("Message")
        media_path = row.get("media_path") or row.get("media") or row.get("Media")
        contacts.append(Contact(normalized, name=name, message=message, media_path=media_path))
    return contacts, invalid
