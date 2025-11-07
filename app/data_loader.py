from __future__ import annotations

import csv
import logging
import pathlib
from typing import Iterable, List

from .phone_utils import Contact, parse_contacts


INPUT_DIR = pathlib.Path("inputs")


def _iter_csv_rows(path: pathlib.Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            yield row


def discover_first_csv() -> pathlib.Path | None:
    candidates = sorted(INPUT_DIR.glob("*.csv"))
    return candidates[0] if candidates else None


def load_contacts(logger: logging.Logger) -> List[Contact]:
    csv_path = discover_first_csv()
    if not csv_path:
        logger.warning("CSV input not found in %s", INPUT_DIR)
        return []
    rows = list(_iter_csv_rows(csv_path))
    contacts, invalid = parse_contacts(rows)
    for item in invalid:
        logger.warning("Skipping invalid phone entry: %s", item or "<empty>")
    skipped = len(invalid)
    logger.info(
        "Loaded %s contacts from %s (skipped %s invalid rows)",
        len(contacts),
        csv_path,
        skipped,
    )
    return contacts


__all__ = ["load_contacts", "discover_first_csv", "INPUT_DIR"]
