from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable


TERM_KEY_RE = re.compile(r"\s+")
TERM_BOUNDARY_RE = r"[A-Za-z0-9_]"


@dataclass
class GlossaryTerm:
    term: str
    occurrences: int = 0


class TechnicalGlossaryStore:
    """Persistent glossary to keep protected terms consistent across large documents."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._terms: dict[str, GlossaryTerm] = {}

    def load(self) -> None:
        if not self.path.exists():
            return

        raw = json.loads(self.path.read_text(encoding="utf-8"))
        terms_raw = raw.get("terms", {}) if isinstance(raw, dict) else {}
        if not isinstance(terms_raw, dict):
            return

        loaded: dict[str, GlossaryTerm] = {}
        for key, value in terms_raw.items():
            if not isinstance(value, dict):
                continue
            term = str(value.get("term", "")).strip()
            if not term:
                continue
            occurrences = int(value.get("occurrences", 0))
            loaded[key] = GlossaryTerm(term=term, occurrences=max(0, occurrences))

        self._terms = loaded

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        payload = {
            "version": 1,
            "terms": {
                key: {"term": entry.term, "occurrences": entry.occurrences}
                for key, entry in sorted(self._terms.items(), key=lambda item: item[0])
            },
        }
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temp_path.replace(self.path)

    @staticmethod
    def normalize_key(term: str) -> str:
        compact = TERM_KEY_RE.sub(" ", term.strip())
        return compact.casefold()

    def upsert_terms(self, terms: Iterable[str]) -> list[str]:
        added_or_seen: list[str] = []
        for raw_term in terms:
            term = raw_term.strip()
            if len(term) < 2:
                continue
            key = self.normalize_key(term)
            existing = self._terms.get(key)
            if existing is None:
                self._terms[key] = GlossaryTerm(term=term, occurrences=1)
                added_or_seen.append(term)
            else:
                existing.occurrences += 1
                added_or_seen.append(existing.term)
        return added_or_seen

    def list_terms(self) -> list[str]:
        return [entry.term for entry in self._terms.values()]

    def terms_for_text(self, text: str) -> list[str]:
        """Return stored terms that appear in text, longest-first for safe replacement."""
        matches: list[str] = []

        for entry in self._terms.values():
            if self._term_in_text(entry.term, text):
                matches.append(entry.term)

        matches.sort(key=len, reverse=True)
        return matches

    @staticmethod
    def _term_in_text(term: str, text: str) -> bool:
        cleaned = term.strip()
        if not cleaned:
            return False

        escaped = re.escape(cleaned).replace(r"\ ", r"\s+")
        if re.search(TERM_BOUNDARY_RE, cleaned):
            pattern = rf"(?<!{TERM_BOUNDARY_RE}){escaped}(?!{TERM_BOUNDARY_RE})"
        else:
            pattern = escaped

        return re.search(pattern, text, flags=re.IGNORECASE) is not None

    def filter_terms(self, predicate: Callable[[str], bool]) -> list[str]:
        removed: list[str] = []
        kept: dict[str, GlossaryTerm] = {}

        for key, entry in self._terms.items():
            if predicate(entry.term):
                kept[key] = entry
            else:
                removed.append(entry.term)

        self._terms = kept
        return removed
