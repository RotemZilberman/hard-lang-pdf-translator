from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Iterable

import httpx


class TranslationCache:
    CACHE_KEY_VERSION = "v3"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._items: dict[str, str] = {}

    def load(self) -> None:
        if not self.path.exists():
            return

        data = json.loads(self.path.read_text(encoding="utf-8"))
        items = data.get("items", {}) if isinstance(data, dict) else {}
        if isinstance(items, dict):
            self._items = {str(key): str(value) for key, value in items.items()}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "items": self._items}
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temp_path.replace(self.path)

    @staticmethod
    def make_key(text: str, source_lang: str, target_lang: str) -> str:
        digest = hashlib.sha1(
            f"{TranslationCache.CACHE_KEY_VERSION}:{source_lang}:{target_lang}:{text}".encode("utf-8")
        ).hexdigest()
        return digest

    def get(self, text: str, source_lang: str, target_lang: str) -> str | None:
        return self._items.get(self.make_key(text, source_lang, target_lang))

    def set(self, text: str, source_lang: str, target_lang: str, translated: str) -> None:
        self._items[self.make_key(text, source_lang, target_lang)] = translated


class GoogleBulkTranslator:
    """Low-cost translator using Google public endpoint with local cache support."""

    URL = "https://translate.googleapis.com/translate_a/single"

    def __init__(
        self,
        *,
        source_lang: str = "auto",
        target_lang: str = "he",
        request_timeout_seconds: float = 20.0,
        max_retries: int = 3,
        retry_backoff_seconds: float = 0.8,
        max_chars_per_request: int = 3200,
        cache: TranslationCache | None = None,
    ) -> None:
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.request_timeout_seconds = request_timeout_seconds
        self.max_retries = max(0, max_retries)
        self.retry_backoff_seconds = max(0.1, retry_backoff_seconds)
        self.max_chars_per_request = max(500, max_chars_per_request)
        self.cache = cache

    def translate_text(self, text: str) -> str:
        if not text.strip():
            return text

        if self.cache is not None:
            cached = self.cache.get(text, self.source_lang, self.target_lang)
            if cached is not None:
                return cached

        translated = self._translate_with_chunking(text)

        if self.cache is not None:
            self.cache.set(text, self.source_lang, self.target_lang, translated)
        return translated

    def translate_batch(self, texts: Iterable[str]) -> list[str]:
        return [self.translate_text(text) for text in texts]

    def _translate_with_chunking(self, text: str) -> str:
        chunks = self._split_text_chunks(text)
        translated_chunks = [self._request_google_translate_with_retry(chunk) for chunk in chunks]
        return "".join(translated_chunks)

    def _split_text_chunks(self, text: str) -> list[str]:
        if len(text) <= self.max_chars_per_request:
            return [text]

        lines = text.splitlines(keepends=True)
        chunks: list[str] = []
        current: list[str] = []
        current_length = 0

        for line in lines:
            line_length = len(line)
            if current and current_length + line_length > self.max_chars_per_request:
                chunks.append("".join(current))
                current = []
                current_length = 0

            if line_length > self.max_chars_per_request:
                start = 0
                while start < line_length:
                    end = min(start + self.max_chars_per_request, line_length)
                    chunks.append(line[start:end])
                    start = end
                continue

            current.append(line)
            current_length += line_length

        if current:
            chunks.append("".join(current))

        return chunks or [text]

    def _request_google_translate_with_retry(self, text: str) -> str:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._request_google_translate(text)
            except Exception as exc:  # pragma: no cover - network retry guard
                last_error = exc
                if attempt >= self.max_retries:
                    break
                delay = self.retry_backoff_seconds * (2**attempt)
                time.sleep(delay)

        if last_error is not None:
            return text
        return text

    def _request_google_translate(self, text: str) -> str:
        params = {
            "client": "gtx",
            "sl": self.source_lang,
            "tl": self.target_lang,
            "dt": "t",
            "q": text,
        }
        headers = {
            "User-Agent": "GoogleTranslate/6.29.59279 (iPhone; iOS 15.4; en; iPhone14,2)",
            "Accept": "application/json",
        }
        with httpx.Client(timeout=self.request_timeout_seconds, headers=headers) as client:
            response = client.get(self.URL, params=params)
            response.raise_for_status()
            payload = response.json()

        translated = self._extract_translation(payload)
        return translated or text

    @staticmethod
    def _extract_translation(payload: object) -> str:
        if not isinstance(payload, list) or not payload:
            return ""
        segments = payload[0]
        if not isinstance(segments, list):
            return ""

        parts: list[str] = []
        for item in segments:
            if isinstance(item, list) and item:
                parts.append(str(item[0]))
        return "".join(parts).strip()
