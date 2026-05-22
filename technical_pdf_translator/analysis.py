from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Iterable, Protocol
from urllib import request as urllib_request


ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,}\b")
IDENTIFIER_RE = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b|\b[a-z]+[A-Z][A-Za-z0-9]*\b")
KERNEL_STYLE_RE = re.compile(r"\bk[A-Za-z0-9_]+\b")
BACKTICK_TERM_RE = re.compile(r"`([^`]{2,64})`")
PATH_TERM_RE = re.compile(r"\b(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\b")
MODULE_PATH_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+\b")
COMMAND_FILE_RE = re.compile(r"\b[A-Za-z0-9_.-]+\.(?:py|efi|exe|sys|ko|dll|so)\b", flags=re.IGNORECASE)
CLI_FLAG_RE = re.compile(r"\B-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*\b")
TERM_BOUNDARY_RE = r"[A-Za-z0-9_]"

DEFAULT_TECHNICAL_SEED_TERMS = {
    "kprobe",
    "VFS",
    "syscall",
    "mutex",
    "spinlock",
    "inode",
    "dentry",
    "mmap",
    "page cache",
    "NUMA",
    "DMA",
    "io_uring",
}

STOPWORDS = {
    "the",
    "and",
    "this",
    "that",
    "with",
    "from",
    "into",
    "system",
    "linux",
    "chapter",
}

GENERIC_NOISE_TERMS = {
    "boot",
    "boots",
    "register",
    "registers",
    "driver",
    "drivers",
    "firmware",
    "firmwares",
    "kernel",
    "thread",
    "threads",
    "module",
    "modules",
    "image",
    "images",
    "stage",
    "stages",
    "phase",
    "phases",
    "manager",
    "managers",
    "loader",
    "loaders",
    "update",
    "updates",
    "assembly",
    "known",
    "kinds",
    "policy",
    "policies",
    "region",
    "regions",
}

LOWERCASE_TECH_ALLOWLIST = {
    "kprobe",
    "chipsec",
    "syscall",
    "mmap",
    "inode",
    "dentry",
    "spinlock",
    "mutex",
    "numa",
    "bios_wp",
    "io_uring",
}

SHORT_ACRONYM_ALLOWLIST = {
    "PR",
}


class TermExtractionBackend(Protocol):
    def extract_terms(self, text: str, known_terms: Iterable[str]) -> list[str]:
        """Return additional terms that should stay in source language."""


@dataclass
class OpenAICompatibleTermBackend:
    model: str
    api_key: str
    base_url: str = "https://api.openai.com/v1"
    request_timeout_seconds: float = 30.0

    def extract_terms(self, text: str, known_terms: Iterable[str]) -> list[str]:
        endpoint = self.base_url.rstrip("/") + "/chat/completions"
        prompt = self._build_prompt(text=text, known_terms=known_terms)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are extracting atomic technical terms that must remain in English "
                        "in a translation to Hebrew. Return strict JSON."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        }

        request_body = json.dumps(payload).encode("utf-8")
        req = urllib_request.Request(
            endpoint,
            data=request_body,
            headers=headers,
            method="POST",
        )
        with urllib_request.urlopen(req, timeout=self.request_timeout_seconds) as response:
            body = json.loads(response.read().decode("utf-8"))

        content = self._extract_content(body)
        return self._parse_terms(content)

    @staticmethod
    def _build_prompt(text: str, known_terms: Iterable[str]) -> str:
        known = ", ".join(sorted(set(term.strip() for term in known_terms if term.strip())))
        return (
            "Task: Identify technical terms that must remain in English in a Hebrew translation.\n"
            "Rules:\n"
            "1. Keep APIs, acronyms, code identifiers, kernel subsystem names, and commands.\n"
            "2. Do not include generic words.\n"
            "3. Output JSON only using schema: {\"terms\": [\"term1\", \"term2\"]}.\n"
            f"Known terms: {known or '[]'}\n"
            "Text:\n"
            f"{text}"
        )

    @staticmethod
    def _extract_content(response_json: dict) -> str:
        choices = response_json.get("choices", [])
        if not choices:
            return ""
        message = choices[0].get("message", {})
        return str(message.get("content", ""))

    @staticmethod
    def _strip_code_fence(text: str) -> str:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-zA-Z0-9_]*", "", cleaned).strip()
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3].strip()
        return cleaned

    def _parse_terms(self, response_text: str) -> list[str]:
        if not response_text.strip():
            return []

        cleaned = self._strip_code_fence(response_text)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            return []

        raw_terms = data.get("terms", []) if isinstance(data, dict) else []
        if not isinstance(raw_terms, list):
            return []

        terms: list[str] = []
        for item in raw_terms:
            term = str(item).strip()
            if term:
                terms.append(term)
        return terms


class ProtectedTermAnalyzer:
    """Hybrid detector: heuristic extraction + optional LLM semantic extraction."""

    def __init__(
        self,
        *,
        llm_backend: TermExtractionBackend | None = None,
        seed_terms: Iterable[str] | None = None,
    ) -> None:
        self._llm_backend = llm_backend
        self._seed_terms = set(seed_terms or DEFAULT_TECHNICAL_SEED_TERMS)

    @classmethod
    def from_env(
        cls,
        *,
        llm_model: str | None,
        llm_base_url: str | None,
        llm_api_key: str | None,
        llm_api_key_env: str,
        seed_terms: Iterable[str] | None = None,
    ) -> "ProtectedTermAnalyzer":
        api_key = llm_api_key or os.getenv(llm_api_key_env, "")
        backend: TermExtractionBackend | None = None
        if llm_model and api_key:
            backend = OpenAICompatibleTermBackend(
                model=llm_model,
                api_key=api_key,
                base_url=llm_base_url or "https://api.openai.com/v1",
            )
        return cls(llm_backend=backend, seed_terms=seed_terms)

    def detect_protected_terms(self, text: str, existing_terms: Iterable[str]) -> list[str]:
        found: set[str] = set()

        existing = [term.strip() for term in existing_terms if term.strip()]
        for term in existing:
            if self.term_in_text(term, text) and self.is_protectable_term(term):
                found.add(term)

        for seed in self._seed_terms:
            if self.term_in_text(seed, text) and self.is_protectable_term(seed):
                found.add(seed)

        for match in ACRONYM_RE.findall(text):
            found.add(match)
        for match in IDENTIFIER_RE.findall(text):
            found.add(match)
        for match in KERNEL_STYLE_RE.findall(text):
            found.add(match)
        for match in BACKTICK_TERM_RE.findall(text):
            found.add(match.strip())
        for match in PATH_TERM_RE.findall(text):
            found.add(match)
        for match in MODULE_PATH_RE.findall(text):
            found.add(match)
        for match in COMMAND_FILE_RE.findall(text):
            found.add(match)

        if self._llm_backend is not None:
            try:
                llm_terms = self._llm_backend.extract_terms(text=text, known_terms=found)
                found.update(llm_terms)
            except Exception:
                # Runtime network failures should not block pipeline execution.
                pass

        cleaned = [self._clean_term(term) for term in found]
        filtered = [term for term in cleaned if self.is_protectable_term(term)]
        return sorted(set(filtered), key=lambda term: (-len(term), term.casefold()))

    @staticmethod
    def _clean_term(term: str) -> str:
        compact = re.sub(r"\s+", " ", term.strip())
        return compact.strip(".,;:()[]{}")

    @staticmethod
    def is_protectable_term(term: str) -> bool:
        cleaned = ProtectedTermAnalyzer._clean_term(term)
        if len(cleaned) < 2:
            return False

        # Terms like "adding/modifying" are natural language, not identifiers.
        if re.fullmatch(r"[A-Za-z]+/[A-Za-z]+", cleaned):
            return False

        normalized = cleaned.casefold()
        if normalized in STOPWORDS:
            return False

        noise_key = normalized.rstrip("s")
        if noise_key in GENERIC_NOISE_TERMS:
            return False

        if PATH_TERM_RE.fullmatch(cleaned):
            return True
        if MODULE_PATH_RE.fullmatch(cleaned):
            return True
        if COMMAND_FILE_RE.fullmatch(cleaned):
            return True
        if IDENTIFIER_RE.fullmatch(cleaned):
            return True
        if KERNEL_STYLE_RE.fullmatch(cleaned):
            return True
        if ACRONYM_RE.fullmatch(cleaned):
            if len(cleaned) <= 2 and cleaned not in SHORT_ACRONYM_ALLOWLIST:
                return False
            return True
        if CLI_FLAG_RE.search(cleaned):
            return True
        if re.search(r"[A-Za-z]\d|\d[A-Za-z]", cleaned):
            return True

        if " " in cleaned:
            parts = [part for part in cleaned.split() if part]
            if not parts:
                return False

            if any(
                ACRONYM_RE.fullmatch(part)
                or IDENTIFIER_RE.fullmatch(part)
                or COMMAND_FILE_RE.fullmatch(part)
                or re.search(r"\d", part)
                for part in parts
            ):
                return True

            if all(part[0].isupper() for part in parts if part[0].isalpha()) and len(parts) <= 4:
                return True
            return False

        if any(char.isupper() for char in cleaned) and not cleaned.islower():
            return True

        return normalized in LOWERCASE_TECH_ALLOWLIST

    @staticmethod
    def should_shield_term(term: str) -> bool:
        """Return True only for terms that are likely to break if translated."""
        cleaned = ProtectedTermAnalyzer._clean_term(term)
        if not cleaned:
            return False

        if PATH_TERM_RE.fullmatch(cleaned):
            return True
        if MODULE_PATH_RE.fullmatch(cleaned):
            return True
        if COMMAND_FILE_RE.fullmatch(cleaned):
            return True
        if IDENTIFIER_RE.fullmatch(cleaned):
            return True
        if KERNEL_STYLE_RE.fullmatch(cleaned):
            return True
        if CLI_FLAG_RE.search(cleaned):
            return True
        if re.search(r"[A-Za-z]\d|\d[A-Za-z]", cleaned):
            return True

        # Avoid shielding pure alphabetic acronyms/words (BIOS, UEFI, boot, etc.)
        # because translation engines usually keep them correctly and placeholders can
        # degrade surrounding grammar in long paragraphs.
        if re.fullmatch(r"[A-Za-z]+", cleaned):
            return False

        if " " in cleaned:
            parts = [part for part in cleaned.split() if part]
            return any(
                IDENTIFIER_RE.fullmatch(part)
                or COMMAND_FILE_RE.fullmatch(part)
                or re.search(r"\d", part)
                for part in parts
            )

        return False

    @staticmethod
    def term_in_text(term: str, text: str) -> bool:
        cleaned = ProtectedTermAnalyzer._clean_term(term)
        if not cleaned:
            return False

        escaped = re.escape(cleaned).replace(r"\ ", r"\s+")
        if re.search(TERM_BOUNDARY_RE, cleaned):
            pattern = rf"(?<!{TERM_BOUNDARY_RE}){escaped}(?!{TERM_BOUNDARY_RE})"
        else:
            pattern = escaped

        return re.search(pattern, text, flags=re.IGNORECASE) is not None
