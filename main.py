from __future__ import annotations

import asyncio
import logging

from app.automation import WhatsAppAutomation
from app.config import AppConfig
from app.data_loader import load_contacts
from app.logging_utils import setup_logging


def main() -> None:
    config = AppConfig.load()
    setup_logging(mask_phones=config.logging.mask_phones)
    logger = logging.getLogger("launcher")
    contacts = load_contacts(logger)
    automation = WhatsAppAutomation(config)
    asyncio.run(automation.run(contacts))


if __name__ == "__main__":
    main()
