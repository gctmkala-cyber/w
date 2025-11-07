from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import pathlib
import random
import urllib.parse
from collections import deque
from dataclasses import dataclass
from typing import Iterable, List, Optional

from playwright.async_api import BrowserContext, Error, Page, TimeoutError as PlaywrightTimeoutError, async_playwright

from .config import AppConfig
from .logging_utils import log_contact_status, mask_phone
from .phone_utils import Contact
from .selectors import load_selectors

SESSIONS_DIR = pathlib.Path("sessions")
OUTPUTS_DIR = pathlib.Path("outputs")
SCREENSHOT_SUFFIX_SENT = "sent"
SCREENSHOT_SUFFIX_TIMEOUT = "timeout"

DEFAULT_MESSAGE_TEMPLATE = (
    "{greeting}! Мы писали вам ранее в WhatsApp. Отвечаем на ваш запрос и будем рады помочь."
)
DEFAULT_GREETING_WITH_NAME = "{name}, здравствуйте"
DEFAULT_GREETING_NO_NAME = "Здравствуйте"

CHAT_URL_TEMPLATE = "https://web.whatsapp.com/send?phone={phone}&text={text}"


@dataclass
class ContactResult:
    contact: Contact
    status: str
    detail: str
    screenshot: Optional[pathlib.Path] = None


class WhatsAppAutomation:
    def __init__(self, config: AppConfig):
        self.config = config
        self.logger = logging.getLogger("whatsapp_automation")
        self.selector_pool = load_selectors()
        self.results: List[ContactResult] = []

    async def run(self, contacts: Iterable[Contact]) -> None:
        contacts = list(contacts)
        if not contacts:
            self.logger.warning("No contacts to process")
            return

        async with async_playwright() as playwright:
            context = await self._launch_context(playwright)
            try:
                await self._prepare_whatsapp(context)
                await self._process_contacts(context, contacts)
            finally:
                await context.close()
        self._persist_results()

    async def _launch_context(self, playwright) -> BrowserContext:
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        user_data_dir = SESSIONS_DIR / "default"
        user_data_dir.mkdir(parents=True, exist_ok=True)
        self.logger.info("Launching Chromium with persistent context at %s", user_data_dir)
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=False,
            channel="chromium",
            viewport={"width": 1280, "height": 800},
            args=["--start-maximized"],
        )
        if self.config.limits.restart_chromium_hours:
            self.logger.info(
                "Chromium restart reminder set to every %s hours",
                self.config.limits.restart_chromium_hours,
            )
        return context

    async def _prepare_whatsapp(self, context: BrowserContext) -> None:
        page = context.pages[0] if context.pages else await context.new_page()
        self.logger.info("Opening WhatsApp Web landing page")
        await page.goto("https://web.whatsapp.com", wait_until="load")
        await self._wait_for_main_screen(page)

    async def _wait_for_main_screen(self, page: Page) -> None:
        selectors = [
            "div[title='Search input textbox']",
            "button[aria-label='New chat']",
            "div[contenteditable='true']",
        ]
        for selector in selectors:
            try:
                await page.wait_for_selector(selector, timeout=30000)
                self.logger.info("Main screen element ready: %s", selector)
                return
            except PlaywrightTimeoutError:
                continue
        self.logger.warning("Main WhatsApp elements did not load in time")

    async def _process_contacts(self, context: BrowserContext, contacts: List[Contact]) -> None:
        send_count = 0
        recent_sends: deque[dt.datetime] = deque()
        for index, contact in enumerate(contacts, start=1):
            await self._respect_hour_limit(recent_sends)
            await self._maybe_pause(send_count)
            try:
                await self._handle_contact(context, contact, index)
                send_count += 1
                recent_sends.append(dt.datetime.now(dt.timezone.utc))
            except Exception as exc:  # noqa: BLE001
                self.logger.exception("Unhandled error for contact %s", contact.phone)
                self.results.append(ContactResult(contact, "error", str(exc)))

    async def _respect_hour_limit(self, recent_sends: deque[dt.datetime]) -> None:
        per_hour = self.config.limits.per_hour
        if not per_hour:
            return
        now = dt.datetime.now(dt.timezone.utc)
        while recent_sends and (now - recent_sends[0]).total_seconds() >= 3600:
            recent_sends.popleft()
        if len(recent_sends) < per_hour:
            return
        wait_seconds = 3600 - (now - recent_sends[0]).total_seconds()
        wait_seconds = max(wait_seconds, 0)
        self.logger.info("Per-hour limit reached (%s). Sleeping %.0f seconds", per_hour, wait_seconds)
        await asyncio.sleep(wait_seconds)

    async def _maybe_pause(self, send_count: int) -> None:
        if send_count and send_count % max(1, self.config.delays.pause_every_n) == 0:
            pause_seconds = random.uniform(
                self.config.delays.pause_min_minutes * 60,
                self.config.delays.pause_max_minutes * 60,
            )
            self.logger.info("Long pause for %.1f seconds after %s messages", pause_seconds, send_count)
            await asyncio.sleep(pause_seconds)
        min_delay = self.config.delays.send_min_seconds
        max_delay = self.config.delays.send_max_seconds
        if max_delay > 0:
            delay = random.uniform(min_delay, max_delay)
            self.logger.info("Sleeping %.2f seconds before next contact", delay)
            await asyncio.sleep(delay)

    async def _handle_contact(self, context: BrowserContext, contact: Contact, index: int) -> None:
        page = await context.new_page()
        masked = mask_phone(contact.phone, self.config.logging.mask_phones)
        self.logger.info("[%s] Opening chat for %s", index, masked)
        try:
            await self._open_chat(page, contact)
            await self._send_payload(page, contact)
            screenshot = await self._capture_screenshot(page, contact, SCREENSHOT_SUFFIX_SENT)
            self.results.append(ContactResult(contact, "sent", "Message sent", screenshot))
            log_contact_status(self.logger, logging.INFO, contact.phone, "Message sent", self.config.logging.mask_phones)
        except PlaywrightTimeoutError as exc:
            self.logger.warning("Timeout while processing %s: %s", contact.phone, exc)
            screenshot = await self._capture_screenshot(page, contact, SCREENSHOT_SUFFIX_TIMEOUT)
            self.results.append(ContactResult(contact, "timeout", str(exc), screenshot))
            log_contact_status(self.logger, logging.WARNING, contact.phone, "Timeout waiting for chat", self.config.logging.mask_phones)
        finally:
            await page.close()

    async def _open_chat(self, page: Page, contact: Contact) -> None:
        text_message = self._prepare_message(contact)
        encoded_text = urllib.parse.quote(text_message, safe="")
        phone_digits = contact.phone.lstrip("+")
        url = CHAT_URL_TEMPLATE.format(phone=phone_digits, text=encoded_text)
        await page.goto(url, wait_until="load")
        await self._wait_for_chat_ready(page)

    async def _wait_for_chat_ready(self, page: Page) -> None:
        selectors = self.selector_pool.get("chat_ready", [])
        fallback_selector = "div[contenteditable='true']"
        last_exception: Optional[Exception] = None
        for selector in selectors:
            try:
                await page.wait_for_selector(selector, timeout=20000, state="visible")
                return
            except PlaywrightTimeoutError as exc:
                last_exception = exc
                continue
        if last_exception is not None:
            self.logger.debug("Falling back to universal selector for chat input")
        await page.wait_for_selector(fallback_selector, timeout=20000, state="visible")

    async def _send_payload(self, page: Page, contact: Contact) -> None:
        message = self._prepare_message(contact)
        await self._send_text(page, message)
        if contact.media_path:
            await self._send_media(page, contact)

    def _prepare_message(self, contact: Contact) -> str:
        if contact.message:
            return contact.message
        greeting = (
            DEFAULT_GREETING_WITH_NAME.format(name=contact.name)
            if contact.name
            else DEFAULT_GREETING_NO_NAME
        )
        return DEFAULT_MESSAGE_TEMPLATE.format(greeting=greeting)

    async def _send_text(self, page: Page, message: str) -> None:
        input_handle = await self._resolve_input(page)
        if not input_handle:
            raise PlaywrightTimeoutError("Input handle unavailable")
        await self._type_like_human(input_handle, message)
        current_text = (await input_handle.inner_text()) if hasattr(input_handle, "inner_text") else ""
        if not (current_text or "").strip():
            self.logger.debug("Input appears empty after typing; using JS fallback")
            await page.evaluate(
                "(el, value) => {"
                " el.focus();"
                " el.textContent = value;"
                " el.dispatchEvent(new InputEvent('input', { bubbles: true }));"
                " }",
                input_handle,
                message,
            )
        await page.keyboard.press("Enter")
        await asyncio.sleep(random.uniform(0.2, 0.6))
        remaining_text = (await input_handle.inner_text()) if hasattr(input_handle, "inner_text") else ""
        if (remaining_text or "").strip():
            self.logger.debug("Enter did not clear input, attempting send button")
            await self._trigger_send(page)

    async def _resolve_input(self, page: Page):
        selectors = list(self.selector_pool.get("chat_ready", []))
        selectors.append("div[contenteditable='true']")
        for selector in selectors:
            try:
                handle = await page.query_selector(selector)
                if handle:
                    return handle
            except Error:
                continue
        return None

    async def _type_like_human(self, handle, text: str) -> None:
        try:
            await handle.click()
        except Error:
            pass
        for char in text:
            delay = random.uniform(0.02, 0.09)
            await handle.type(char, delay=delay)
        if not text:
            return

    async def _send_media(self, page: Page, contact: Contact) -> None:
        media_path = pathlib.Path(os.path.expanduser(contact.media_path))
        if not media_path.exists():
            self.logger.warning("Media file %s does not exist", media_path)
            return
        uploader = await self._resolve_media_uploader(page)
        if not uploader:
            self.logger.warning("Media uploader not found, sending text only")
            return
        await uploader.set_input_files(str(media_path))
        await self._wait_for_media_preview(page)
        caption = contact.message or ""
        if caption:
            await self._type_caption(page, caption)
        await self._trigger_send(page)

    async def _resolve_media_uploader(self, page: Page):
        selectors = self.selector_pool.get("media_uploader", [])
        for selector in selectors:
            try:
                handle = await page.query_selector(selector)
                if handle:
                    return handle
            except Error:
                continue
        return None

    async def _wait_for_media_preview(self, page: Page) -> None:
        try:
            await page.wait_for_selector("[data-icon='send']", timeout=20000)
        except PlaywrightTimeoutError:
            self.logger.debug("Media preview selector timed out")

    async def _type_caption(self, page: Page, caption: str) -> None:
        selectors = list(self.selector_pool.get("media_caption", [])) + ["div[contenteditable='true']"]
        for selector in selectors:
            try:
                handle = await page.query_selector(selector)
                if handle:
                    await self._type_like_human(handle, caption)
                    return
            except Error:
                continue
        self.logger.debug("Caption field not found; sending media without caption")

    async def _trigger_send(self, page: Page) -> None:
        send_selectors = self.selector_pool.get("send_button", [])
        for selector in send_selectors:
            try:
                element = await page.query_selector(selector)
                if element:
                    await element.click()
                    return
            except Error:
                continue
        await page.keyboard.press("Enter")

    async def _capture_screenshot(self, page: Page, contact: Contact, suffix: str) -> Optional[pathlib.Path]:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        masked = mask_phone(contact.phone, True).replace("+", "")
        filename = f"{timestamp}_{masked}_{suffix}.png"
        path = OUTPUTS_DIR / filename
        try:
            await page.screenshot(path=str(path))
            return path
        except Error:
            return None

    def _persist_results(self) -> None:
        if not self.results:
            return
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = OUTPUTS_DIR / f"results_{timestamp}.csv"
        import csv

        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["phone", "status", "detail", "screenshot"])
            for result in self.results:
                writer.writerow(
                    [
                        result.contact.phone,
                        result.status,
                        result.detail,
                        result.screenshot or "",
                    ]
                )
        self.logger.info("Saved results report to %s", path)


__all__ = ["WhatsAppAutomation"]
