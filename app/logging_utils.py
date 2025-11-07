from __future__ import annotations

import logging
import pathlib
from typing import Optional


LOG_DIR = pathlib.Path("logs")
LOG_FILE = LOG_DIR / "app.log"


def setup_logging(mask_phones: bool = True) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    logging.info("Logging initialized. Masking enabled=%s", mask_phones)


def mask_phone(phone: str, enable: bool = True) -> str:
    if not enable or not phone:
        return phone
    digits = [c for c in phone if c.isdigit()]
    if len(digits) <= 4:
        return phone
    return f"{phone[:2]}****{phone[-2:]}"


def log_contact_status(
    logger: logging.Logger,
    level: int,
    phone: str,
    message: str,
    mask: bool = True,
    extra: Optional[dict] = None,
) -> None:
    masked = mask_phone(phone, mask)
    logger.log(level, "%s: %s", masked, message, extra=extra)
