from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable


WORD_BOUNDARY = r"[A-Za-z0-9_]"
INFLECTION_SUFFIX_RE = r"(?P<suffix>(?:'s|’s|s'|s’|es|s|S)?)"


@dataclass
class ShieldedText:
    text: str
    token_to_term: dict[str, str] = field(default_factory=dict)

    def restore(self, translated_text: str) -> str:
        restored = translated_text
        for token in sorted(self.token_to_term.keys(), key=len, reverse=True):
            restored = restored.replace(token, self.token_to_term[token])
        return restored


class TokenShielder:
    """Protects technical terms by converting them to stable sentinel tokens."""

    TOKEN_PREFIX = "ZZZTKN"
    TOKEN_SUFFIX = "ZZZ"

    @staticmethod
    def _make_pattern(term: str) -> re.Pattern[str]:
        escaped = re.escape(term.strip())
        escaped = escaped.replace(r"\ ", r"\s+")
        pattern = rf"(?<!{WORD_BOUNDARY})(?P<term>{escaped}){INFLECTION_SUFFIX_RE}(?!{WORD_BOUNDARY})"
        return re.compile(pattern, flags=re.IGNORECASE)

    @classmethod
    def _make_token(cls, index: int) -> str:
        return f"{cls.TOKEN_PREFIX}{index:04d}{cls.TOKEN_SUFFIX}"

    def shield_terms(self, text: str, terms: Iterable[str]) -> ShieldedText:
        shielded = text
        token_map: dict[str, str] = {}

        unique_terms = [term.strip() for term in terms if term and term.strip()]
        unique_terms = sorted(
            set(unique_terms),
            key=lambda term: (-len(term), term.casefold()),
        )

        token_index = 0
        for term in unique_terms:
            token_index += 1
            token_base = self._make_token(token_index)
            token_map[token_base] = term
            pattern = self._make_pattern(term)

            def replace(match: re.Match[str]) -> str:
                suffix = match.group("suffix") or ""
                return token_base + suffix

            shielded = pattern.sub(replace, shielded)

        return ShieldedText(text=shielded, token_to_term=token_map)
