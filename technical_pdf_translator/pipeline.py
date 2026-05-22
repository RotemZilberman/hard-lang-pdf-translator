from __future__ import annotations

import hashlib
import html
import importlib
import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .analysis import ProtectedTermAnalyzer
from .glossary import TechnicalGlossaryStore
from .segmentation import PDFTextSegment, PDFSegmenter, SegmentClassifier
from .shielding import TokenShielder
from .translation import GoogleBulkTranslator, TranslationCache


LTR_MARK = "\u200e"
RTL_MARK = "\u200f"
ASCII_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_./-]*")
DOUBLE_HYPHEN_HEB_TO_LATIN_RE = re.compile(r"([\u0590-\u05FF])--([A-Za-z])")
DOUBLE_HYPHEN_LATIN_TO_HEB_RE = re.compile(r"([A-Za-z])--([\u0590-\u05FF])")
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?])")
FIRST_STRONG_RTL_RE = re.compile(r"[A-Za-z\u0590-\u05FF]")
MONO_FONT_HINTS = ("courier", "consolas", "mono", "menlo", "sourcecode")
SERIF_FONT_HINTS = (
    "times",
    "georgia",
    "garamond",
    "serif",
    "baskerville",
    "newbaskerville",
    "palatino",
    "book",
    "roman",
)
FONT_STYLE_HINTS_BOLD = ("bold", "black", "semibold", "demi")
FONT_STYLE_HINTS_ITALIC = ("italic", "oblique")
CODE_LINE_PLACEHOLDER_PREFIX = "-CODELINE_"
HEBREW_PLURAL_SUFFIXES = ("ים", "ות")
HEBREW_PREFIX_LETTERS = {"ו", "ה", "ב", "כ", "ל", "מ", "ש"}

HEBREW_FONT_STACK_CANDIDATES = (
    # Sans-family stack
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Tahoma.ttf",
    "/System/Library/Fonts/Supplemental/Tahoma Bold.ttf",
    "/System/Library/Fonts/Supplemental/Microsoft Sans Serif.ttf",
    "/System/Library/Fonts/LucidaGrande.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansHebrew-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansHebrew-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    # Serif-family stack
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman Bold Italic.ttf",
    "/Library/Fonts/Times New Roman.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerifHebrew-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerifHebrew-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    # Monospace stack
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    "/System/Library/Fonts/Supplemental/Courier New Italic.ttf",
    "/System/Library/Fonts/Supplemental/Courier New Bold Italic.ttf",
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/SFNSMonoItalic.ttf",
    "/System/Library/Fonts/Supplemental/PTMono.ttc",
    "/Library/Fonts/Courier New.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
)
HEBREW_REGULAR_CANDIDATE_FONTS = (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
HEBREW_SERIF_CANDIDATE_FONTS = (
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/Library/Fonts/Times New Roman.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
)
HEBREW_MONO_CANDIDATE_FONTS = (
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
    "/System/Library/Fonts/Supplemental/PTMono.ttc",
    "/Library/Fonts/Courier New.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)


def _load_fitz():
    try:
        return importlib.import_module("fitz")
    except ImportError:
        return None


def _first_existing_path(candidates: tuple[str, ...]) -> str | None:
    for path in candidates:
        if Path(path).exists():
            return path
    return None


@dataclass
class PipelineConfig:
    source_lang: str = "en"
    target_lang: str = "he"
    glossary_path: str = "technical_glossary.json"
    cache_path: str = "translation_cache.json"
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_api_key_env: str = "OPENAI_API_KEY"
    enable_ocr: bool = False
    ocr_language: str = "eng"
    seed_terms: list[str] = field(default_factory=list)
    preserve_images: bool = True
    font_family_mode: str = "auto"
    hebrew_font_regular: str | None = None
    hebrew_font_serif: str | None = None
    hebrew_font_mono: str | None = None
    translator_max_retries: int = 3
    translator_retry_backoff_seconds: float = 0.8
    translator_max_chars_per_request: int = 3200
    enable_bidi_marks: bool = False
    enable_term_shielding: bool = False


@dataclass
class SegmentTranslation:
    segment: PDFTextSegment
    translated_text: str
    protected_terms: list[str]


@dataclass
class CodeMaskedSegment:
    masked_text: str
    placeholder_to_line: dict[str, str]
    code_line_count: int
    prose_line_count: int


class RTLFormatter:
    """Applies RTL direction marks and wraps English tokens for stable BiDi rendering."""

    def __init__(self, *, enable_marks: bool = False) -> None:
        self.enable_marks = enable_marks

    def format_hebrew(self, text: str, protected_terms: list[str]) -> str:
        if not self.enable_marks:
            return text

        formatted = text
        for term in sorted(set(protected_terms), key=len, reverse=True):
            escaped = re.escape(term)
            pattern = re.compile(rf"(?<![A-Za-z0-9_])({escaped})(?![A-Za-z0-9_])")
            formatted = pattern.sub(lambda m: f"{LTR_MARK}{m.group(1)}{LTR_MARK}", formatted)

        # Wrap remaining ASCII words (commands, paths) so they keep left-to-right flow.
        formatted = ASCII_WORD_RE.sub(lambda m: f"{LTR_MARK}{m.group(0)}{LTR_MARK}", formatted)
        return RTL_MARK + formatted


class TechnicalPDFTranslationPipeline:
    def __init__(self, config: PipelineConfig) -> None:
        self.config = config
        self._font_support_cache: dict[str, bool] = {}
        self._font_alias_cache: dict[tuple[str, str], str] = {}
        self._hebrew_font_paths_by_profile: dict[str, list[str]] = {
            "sans": [],
            "serif": [],
            "mono": [],
        }
        self._prepare_target_language_fonts()
        self.glossary = TechnicalGlossaryStore(config.glossary_path)
        self.cache = TranslationCache(config.cache_path)
        self.segmenter = PDFSegmenter(
            enable_ocr=config.enable_ocr,
            ocr_language=config.ocr_language,
        )
        self.term_analyzer = ProtectedTermAnalyzer.from_env(
            llm_model=config.llm_model,
            llm_base_url=config.llm_base_url,
            llm_api_key=config.llm_api_key,
            llm_api_key_env=config.llm_api_key_env,
            seed_terms=config.seed_terms,
        )
        self.shielder = TokenShielder()
        self.translator = GoogleBulkTranslator(
            source_lang=config.source_lang,
            target_lang=config.target_lang,
            max_retries=config.translator_max_retries,
            retry_backoff_seconds=config.translator_retry_backoff_seconds,
            max_chars_per_request=config.translator_max_chars_per_request,
            cache=self.cache,
        )
        self.rtl = RTLFormatter(enable_marks=config.enable_bidi_marks)

    @staticmethod
    def _contains_hebrew(text: str) -> bool:
        return any("\u0590" <= ch <= "\u05FF" for ch in text)

    @staticmethod
    def _unwrap_prose_lines(lines: list[str]) -> str:
        merged = ""
        for raw_line in lines:
            part = raw_line.strip()
            if not part:
                continue

            if not merged:
                merged = part
                continue

            # Undo source line-wrap hyphenation like "flex-\nibility".
            if merged.endswith("-"):
                merged = merged[:-1] + part
            else:
                merged += " " + part

        return merged

    def _prepare_masked_text_for_translation(self, masked: CodeMaskedSegment) -> str:
        normalized_lines: list[str] = []
        prose_buffer: list[str] = []
        placeholder_lines = set(masked.placeholder_to_line.keys())

        def flush_prose() -> None:
            if not prose_buffer:
                return
            merged = self._unwrap_prose_lines(prose_buffer)
            prose_buffer.clear()
            if merged:
                normalized_lines.append(merged)

        for raw_line in masked.masked_text.splitlines():
            line = raw_line.rstrip()

            if line in placeholder_lines:
                flush_prose()
                normalized_lines.append(line)
                continue

            if not line.strip():
                flush_prose()
                if normalized_lines and normalized_lines[-1] != "":
                    normalized_lines.append("")
                continue

            prose_buffer.append(line)

        flush_prose()
        while normalized_lines and normalized_lines[-1] == "":
            normalized_lines.pop()

        return "\n".join(normalized_lines)

    @staticmethod
    def _is_hebrew_char(char: str) -> bool:
        return "\u0590" <= char <= "\u05FF"

    @staticmethod
    def _is_latin_token_char(char: str) -> bool:
        return char.isascii() and (char.isalnum() or char in "_./-")

    @classmethod
    def _normalize_mixed_script_spacing(cls, text: str) -> str:
        if len(text) < 2:
            return text

        normalized: list[str] = [text[0]]
        for index in range(1, len(text)):
            previous = text[index - 1]
            current = text[index]

            latin_to_hebrew = cls._is_latin_token_char(previous) and cls._is_hebrew_char(current)
            hebrew_to_latin = cls._is_hebrew_char(previous) and cls._is_latin_token_char(current)

            if latin_to_hebrew:
                # Keep common Hebrew plural suffixes attached: registerים, driverות.
                suffix = text[index : index + 2]
                if suffix not in HEBREW_PLURAL_SUFFIXES and normalized[-1] not in {" ", "\n", "\t", "-"}:
                    normalized.append(" ")
            elif hebrew_to_latin and normalized[-1] not in {" ", "\n", "\t", "-"}:
                prefix_start = index - 1
                while prefix_start > 0 and cls._is_hebrew_char(text[prefix_start - 1]):
                    prefix_start -= 1
                prefix_chunk = text[prefix_start:index]
                is_prefix_chunk = (
                    0 < len(prefix_chunk) <= 2
                    and all(char in HEBREW_PREFIX_LETTERS for char in prefix_chunk)
                )
                normalized.append("-" if is_prefix_chunk else " ")

            normalized.append(current)

        cleaned = "".join(normalized)
        cleaned = DOUBLE_HYPHEN_HEB_TO_LATIN_RE.sub(r"\1-\2", cleaned)
        cleaned = DOUBLE_HYPHEN_LATIN_TO_HEB_RE.sub(r"\1-\2", cleaned)
        cleaned = SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
        return cleaned

    @staticmethod
    def _first_strong_bidi_char(text: str) -> str | None:
        match = FIRST_STRONG_RTL_RE.search(text)
        return match.group(0) if match else None

    @classmethod
    def _prepare_text_for_fitz_rendering(cls, text: str) -> str:
        if not cls._contains_hebrew(text):
            return text

        prepared_lines: list[str] = []
        for line in text.splitlines():
            strong_char = cls._first_strong_bidi_char(line)
            if strong_char and strong_char.isascii() and strong_char.isalpha():
                prepared_lines.append(RTL_MARK + line)
            else:
                prepared_lines.append(line)

        return "\n".join(prepared_lines)

    @staticmethod
    def _should_justify_hebrew_block(text: str, segment_kind: str) -> bool:
        if segment_kind not in {"text", "ocr"}:
            return False

        prose = " ".join(line.strip() for line in text.splitlines() if line.strip())
        if not prose:
            return False

        if SegmentClassifier.is_probably_code_line(prose):
            return False

        word_count = len(prose.split())
        return word_count >= 14

    @staticmethod
    def _font_style_flags(font_name: str) -> tuple[bool, bool]:
        lowered = (font_name or "").casefold()
        is_bold = any(hint in lowered for hint in FONT_STYLE_HINTS_BOLD)
        is_italic = any(hint in lowered for hint in FONT_STYLE_HINTS_ITALIC)
        return is_bold, is_italic

    @staticmethod
    def _classify_hebrew_candidate_profile(path: str) -> str:
        lowered = Path(path).name.casefold()
        if any(hint in lowered for hint in ("courier", "mono")):
            return "mono"
        if any(hint in lowered for hint in ("sans", "arial", "tahoma", "helvetica", "lucida")):
            return "sans"
        if any(hint in lowered for hint in ("times", "serif", "roman", "garamond")):
            return "serif"
        return "sans"

    @staticmethod
    def _append_unique_font(paths: list[str], path: str) -> None:
        if path and path not in paths:
            paths.append(path)

    def _font_supports_hebrew_and_latin(self, path: str) -> bool:
        cached = self._font_support_cache.get(path)
        if cached is not None:
            return cached

        fitz_module = _load_fitz()
        if fitz_module is None:
            self._font_support_cache[path] = False
            return False

        ok = False
        try:
            font = fitz_module.Font(fontfile=path)
            ok = bool(font.has_glyph(ord("א"))) and bool(font.has_glyph(ord("A")))
        except Exception:
            ok = False

        self._font_support_cache[path] = ok
        return ok

    def _discover_hebrew_font_candidates(self) -> list[str]:
        candidates: list[str] = []

        for path in HEBREW_FONT_STACK_CANDIDATES:
            if Path(path).exists() and self._font_supports_hebrew_and_latin(path):
                self._append_unique_font(candidates, path)

        roots = (
            Path("/System/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
            Path("/Library/Fonts"),
            Path("/usr/share/fonts"),
        )
        name_hints = (
            "hebrew",
            "arial",
            "times",
            "courier",
            "tahoma",
            "lucida",
            "noto",
            "dejavu",
            "liberation",
            "free",
            "sans",
            "serif",
            "mono",
        )

        for root in roots:
            if not root.exists():
                continue
            for file_path in root.rglob("*"):
                if file_path.suffix.casefold() not in {".ttf", ".otf", ".ttc"}:
                    continue
                lowered_name = file_path.name.casefold()
                if not any(hint in lowered_name for hint in name_hints):
                    continue
                string_path = str(file_path)
                if self._font_supports_hebrew_and_latin(string_path):
                    self._append_unique_font(candidates, string_path)

        return candidates

    def _build_hebrew_font_profile_stacks(self) -> dict[str, list[str]]:
        discovered = self._discover_hebrew_font_candidates()
        by_profile: dict[str, list[str]] = {"sans": [], "serif": [], "mono": []}

        manual_inputs = (
            (self.config.hebrew_font_regular, "sans"),
            (self.config.hebrew_font_serif, "serif"),
            (self.config.hebrew_font_mono, "mono"),
        )
        for path, profile in manual_inputs:
            if path and Path(path).exists():
                self._append_unique_font(by_profile[profile], path)

        for path in discovered:
            profile = self._classify_hebrew_candidate_profile(path)
            self._append_unique_font(by_profile[profile], path)

        all_fonts = by_profile["sans"] + by_profile["serif"] + by_profile["mono"]
        if not all_fonts:
            raise RuntimeError(
                "No Hebrew-capable font file found. Provide --hebrew-font-regular "
                "(and optionally --hebrew-font-serif/--hebrew-font-mono)."
            )

        if not by_profile["sans"]:
            by_profile["sans"] = list(all_fonts)
        if not by_profile["serif"]:
            by_profile["serif"] = list(by_profile["sans"])
        if not by_profile["mono"]:
            by_profile["mono"] = list(by_profile["sans"])

        return by_profile

    def _prepare_target_language_fonts(self) -> None:
        target = (self.config.target_lang or "").casefold()
        if not target.startswith("he"):
            return

        self._hebrew_font_paths_by_profile = self._build_hebrew_font_profile_stacks()

        if not self.config.hebrew_font_regular:
            self.config.hebrew_font_regular = self._hebrew_font_paths_by_profile["sans"][0]
        if not self.config.hebrew_font_serif:
            self.config.hebrew_font_serif = self._hebrew_font_paths_by_profile["serif"][0]
        if not self.config.hebrew_font_mono:
            self.config.hebrew_font_mono = self._hebrew_font_paths_by_profile["mono"][0]

    @staticmethod
    def _classify_font_profile(font_name: str) -> str:
        lowered = (font_name or "").casefold()
        if any(hint in lowered for hint in MONO_FONT_HINTS):
            return "mono"
        if any(hint in lowered for hint in SERIF_FONT_HINTS):
            return "serif"
        return "sans"

    def _font_alias_for_path(self, profile: str, path: str) -> str:
        key = (profile, path)
        cached = self._font_alias_cache.get(key)
        if cached:
            return cached

        stem = re.sub(r"[^A-Za-z0-9]+", "_", Path(path).stem).strip("_").lower()
        digest = hashlib.sha1(path.encode("utf-8")).hexdigest()[:8]
        alias = f"he_{profile}_{stem[:24]}_{digest}"
        self._font_alias_cache[key] = alias
        return alias

    def _score_hebrew_font_candidate(
        self,
        *,
        path: str,
        source_font_name: str,
        profile: str,
        index: int,
    ) -> float:
        source_bold, source_italic = self._font_style_flags(source_font_name)
        candidate_name = Path(path).name.casefold()
        candidate_bold, candidate_italic = self._font_style_flags(candidate_name)

        score = 200.0 - float(index)
        if source_bold == candidate_bold:
            score += 8.0
        elif source_bold and not candidate_bold:
            score -= 4.0

        if source_italic == candidate_italic:
            score += 5.0
        elif source_italic and not candidate_italic:
            score -= 3.0

        if profile == "serif" and any(tag in candidate_name for tag in ("times", "serif", "roman")):
            score += 6.0
        if profile == "mono" and any(tag in candidate_name for tag in ("courier", "mono", "code")):
            score += 6.0
        if profile == "sans" and any(tag in candidate_name for tag in ("arial", "tahoma", "sans", "lucida")):
            score += 4.0

        return score

    def _pick_best_hebrew_font_path(self, profile: str, source_font_name: str) -> str | None:
        candidates = self._hebrew_font_paths_by_profile.get(profile, [])
        if not candidates:
            candidates = self._hebrew_font_paths_by_profile.get("sans", [])
        if not candidates:
            return None

        scored = [
            (
                self._score_hebrew_font_candidate(
                    path=path,
                    source_font_name=source_font_name,
                    profile=profile,
                    index=index,
                ),
                path,
            )
            for index, path in enumerate(candidates)
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[0][1]

    def _resolve_font_choice(self, source_font_name: str) -> tuple[str, str | None]:
        mode = (self.config.font_family_mode or "auto").casefold()
        profile = mode if mode in {"sans", "serif", "mono"} else self._classify_font_profile(source_font_name)
        target_is_hebrew = (self.config.target_lang or "").casefold().startswith("he")

        if target_is_hebrew:
            chosen = self._pick_best_hebrew_font_path(profile, source_font_name)
            if chosen:
                return (self._font_alias_for_path(profile, chosen), chosen)

            if profile == "mono" and self.config.hebrew_font_mono:
                return ("he_mono", self.config.hebrew_font_mono)
            if profile == "serif" and self.config.hebrew_font_serif:
                return ("he_serif", self.config.hebrew_font_serif)
            return ("he_regular", self.config.hebrew_font_regular)

        if profile == "mono":
            if self.config.hebrew_font_mono:
                return ("he_mono", self.config.hebrew_font_mono)
            return ("cour", None)

        if profile == "serif":
            if self.config.hebrew_font_serif:
                return ("he_serif", self.config.hebrew_font_serif)
            return ("tiro", None)

        if self.config.hebrew_font_regular:
            return ("he_regular", self.config.hebrew_font_regular)
        return ("helv", None)

    def translate_pdf(
        self,
        input_pdf_path: str,
        output_pdf_path: str,
        *,
        debug_report_path: str | None = None,
    ) -> dict[str, int]:
        fitz_module = _load_fitz()
        if fitz_module is None:
            raise RuntimeError("PyMuPDF (fitz) is required for the pipeline")

        self.glossary.load()
        self.glossary.filter_terms(self.term_analyzer.is_protectable_term)
        self.cache.load()

        segments = self.segmenter.extract_segments(input_pdf_path)
        translations, skipped_inline_code = self._translate_segments(segments)
        stats = self._render_translations(
            input_pdf_path=input_pdf_path,
            output_pdf_path=output_pdf_path,
            translations=translations,
            all_segments=segments,
            fitz_module=fitz_module,
            skipped_inline_code=skipped_inline_code,
        )

        self.glossary.save()
        self.cache.save()

        if debug_report_path:
            self._write_debug_report(
                debug_report_path=debug_report_path,
                input_pdf_path=input_pdf_path,
                output_pdf_path=output_pdf_path,
                all_segments=segments,
                translations=translations,
                stats=stats,
            )

        return stats

    @staticmethod
    def _mask_code_lines_for_translation(text: str) -> CodeMaskedSegment:
        lines = text.splitlines()
        masked_lines: list[str] = []
        placeholder_to_line: dict[str, str] = {}
        code_line_count = 0

        for line in lines:
            if SegmentClassifier.is_probably_code_line(line):
                code_line_count += 1
                placeholder = (
                    f"{CODE_LINE_PLACEHOLDER_PREFIX}{code_line_count:04d}-"
                )
                placeholder_to_line[placeholder] = line
                masked_lines.append(placeholder)
            else:
                masked_lines.append(line)

        prose_line_count = max(0, len(lines) - code_line_count)
        return CodeMaskedSegment(
            masked_text="\n".join(masked_lines),
            placeholder_to_line=placeholder_to_line,
            code_line_count=code_line_count,
            prose_line_count=prose_line_count,
        )

    @staticmethod
    def _restore_code_placeholders(
        text: str,
        placeholder_to_line: dict[str, str],
    ) -> str:
        restored = text
        for placeholder in sorted(placeholder_to_line.keys(), key=len, reverse=True):
            restored = restored.replace(placeholder, placeholder_to_line[placeholder])
        return restored

    def _format_segment_text_preserving_code(
        self,
        text: str,
        *,
        protected_terms: list[str],
    ) -> str:
        lines: list[str] = []
        prose_buffer: list[str] = []

        def flush_prose() -> None:
            if not prose_buffer:
                return
            merged = self._unwrap_prose_lines(prose_buffer)
            prose_buffer.clear()
            if not merged:
                return
            normalized = self._normalize_mixed_script_spacing(merged)
            lines.append(self.rtl.format_hebrew(normalized, protected_terms))

        for line in text.splitlines():
            if SegmentClassifier.is_probably_code_line(line):
                flush_prose()
                lines.append(line)
                continue
            if not line.strip():
                flush_prose()
                if lines and lines[-1] != "":
                    lines.append("")
                continue

            prose_buffer.append(line)

        flush_prose()
        return "\n".join(lines)

    def _translate_segments(self, segments: list[PDFTextSegment]) -> tuple[list[SegmentTranslation], int]:
        translated_segments: list[SegmentTranslation] = []
        skipped_inline_code = 0

        for segment in segments:
            if segment.kind in {"diagram", "formula"}:
                continue
            if not segment.text.strip():
                continue

            if segment.kind not in {"text", "ocr", "code"}:
                continue

            masked = self._mask_code_lines_for_translation(segment.text)
            if segment.kind == "code":
                total_lines = max(1, masked.code_line_count + masked.prose_line_count)
                code_ratio = masked.code_line_count / total_lines
                # Keep code-dominant blocks untouched, but allow prose-dominant
                # misclassified blocks to be translated.
                if code_ratio >= 0.2 or masked.prose_line_count == 0:
                    skipped_inline_code += 1
                    continue
            elif masked.code_line_count > 0 and masked.prose_line_count == 0:
                skipped_inline_code += 1
                continue

            analysis_text = "\n".join(
                line
                for line in segment.text.splitlines()
                if not SegmentClassifier.is_probably_code_line(line)
            )
            if not analysis_text.strip():
                analysis_text = segment.text

            current_glossary_terms = self.glossary.list_terms()
            detected_terms = self.term_analyzer.detect_protected_terms(
                text=analysis_text,
                existing_terms=current_glossary_terms,
            )
            self.glossary.upsert_terms(detected_terms)

            protected_terms = [
                term
                for term in self.glossary.terms_for_text(analysis_text)
                if self.term_analyzer.is_protectable_term(term)
                and self.term_analyzer.should_shield_term(term)
            ]
            normalized_masked_text = self._prepare_masked_text_for_translation(masked)
            if self.config.enable_term_shielding and protected_terms:
                shielded = self.shielder.shield_terms(normalized_masked_text, protected_terms)
                text_for_translation = shielded.text
            else:
                shielded = None
                text_for_translation = normalized_masked_text

            try:
                translated = self.translator.translate_text(text_for_translation)
            except Exception:
                translated = normalized_masked_text

            restored = shielded.restore(translated) if shielded is not None else translated
            restored_with_code = self._restore_code_placeholders(
                restored,
                masked.placeholder_to_line,
            )
            formatted = self._format_segment_text_preserving_code(
                restored_with_code,
                protected_terms=protected_terms,
            )

            translated_segments.append(
                SegmentTranslation(
                    segment=segment,
                    translated_text=formatted,
                    protected_terms=protected_terms,
                )
            )

        return translated_segments, skipped_inline_code

    def _render_translations(
        self,
        *,
        input_pdf_path: str,
        output_pdf_path: str,
        translations: list[SegmentTranslation],
        all_segments: list[PDFTextSegment],
        fitz_module,
        skipped_inline_code: int,
    ) -> dict[str, int]:
        by_page: dict[int, list[SegmentTranslation]] = defaultdict(list)
        for item in translations:
            by_page[item.segment.page_index].append(item)

        diagram_rects_by_page: dict[int, list[tuple[float, float, float, float]]] = defaultdict(list)
        for segment in all_segments:
            if segment.kind == "diagram":
                diagram_rects_by_page[segment.page_index].append(segment.bbox)

        skipped_overlap_image = 0
        insertion_overflow_count = 0

        with fitz_module.open(input_pdf_path) as document:
            for page_index, items in by_page.items():
                page = document[page_index]
                registered_fonts: set[str] = set()
                drawable_items: list[tuple[SegmentTranslation, object]] = []

                for item in items:
                    rect = fitz_module.Rect(*item.segment.bbox)
                    if self._overlaps_any_diagram(
                        fitz_module=fitz_module,
                        rect=rect,
                        diagram_bboxes=diagram_rects_by_page.get(page_index, []),
                    ):
                        skipped_overlap_image += 1
                        continue
                    drawable_items.append((item, rect))
                    page.add_redact_annot(rect, fill=(1, 1, 1))

                remove_mode = getattr(
                    fitz_module,
                    "PDF_REDACT_IMAGE_REMOVE",
                    fitz_module.PDF_REDACT_IMAGE_NONE,
                )
                image_mode = (
                    fitz_module.PDF_REDACT_IMAGE_NONE
                    if self.config.preserve_images
                    else remove_mode
                )
                page.apply_redactions(images=image_mode)

                for item, rect in drawable_items:
                    font_name, font_file = self._resolve_font_choice(item.segment.font_name)
                    render_text = self._prepare_text_for_fitz_rendering(item.translated_text)
                    has_hebrew_render_text = self._contains_hebrew(render_text)
                    target_is_hebrew = (self.config.target_lang or "").casefold().startswith("he")
                    rtl_prose_block = (
                        target_is_hebrew
                        and item.segment.kind in {"text", "ocr"}
                        and not SegmentClassifier.is_probably_code_line(render_text)
                    )
                    if has_hebrew_render_text or rtl_prose_block:
                        align_mode = (
                            fitz_module.TEXT_ALIGN_JUSTIFY
                            if self._should_justify_hebrew_block(
                                render_text,
                                item.segment.kind,
                            )
                            else fitz_module.TEXT_ALIGN_RIGHT
                        )
                    else:
                        align_mode = fitz_module.TEXT_ALIGN_LEFT
                    inserted_ok = self._insert_textbox_with_fallback(
                        page=page,
                        rect=fitz_module.Rect(
                            rect.x0 + 0.3,
                            rect.y0 + 0.5,
                            rect.x1 - 0.3,
                            rect.y1 - 0.5,
                        ),
                        text=render_text,
                        fallback_text=item.segment.text,
                        font_size=max(6.0, min(16.0, item.segment.font_size)),
                        fitz_module=fitz_module,
                        font_name=font_name,
                        font_file=font_file,
                        color=item.segment.text_color,
                        align=align_mode,
                        registered_fonts=registered_fonts,
                    )
                    if not inserted_ok:
                        insertion_overflow_count += 1

            output_path = Path(output_pdf_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            document.save(output_pdf_path)

        skipped_code = sum(1 for segment in all_segments if segment.kind == "code")
        skipped_formula = sum(1 for segment in all_segments if segment.kind == "formula")
        skipped_diagram = sum(1 for segment in all_segments if segment.kind == "diagram")

        return {
            "segments_total": len(all_segments),
            "segments_translated": len(translations),
            "segments_skipped_code": skipped_code,
            "segments_skipped_formula": skipped_formula,
            "segments_skipped_diagram": skipped_diagram,
            "segments_skipped_overlap_image": skipped_overlap_image,
            "segments_skipped_inline_code": skipped_inline_code,
            "segments_overflowed_layout": insertion_overflow_count,
            "images_preserved": int(self.config.preserve_images),
        }

    @staticmethod
    def _overlaps_any_diagram(
        *,
        fitz_module,
        rect,
        diagram_bboxes: list[tuple[float, float, float, float]],
        overlap_threshold: float = 0.18,
    ) -> bool:
        if not diagram_bboxes:
            return False

        for bbox in diagram_bboxes:
            diagram_rect = fitz_module.Rect(*bbox)
            intersection = rect & diagram_rect
            if intersection.is_empty:
                continue
            overlap = intersection.get_area() / max(1.0, rect.get_area())
            if overlap >= overlap_threshold:
                return True
        return False

    @staticmethod
    def _to_css_rgb(color: tuple[float, float, float]) -> str:
        red = max(0, min(255, int(round(color[0] * 255))))
        green = max(0, min(255, int(round(color[1] * 255))))
        blue = max(0, min(255, int(round(color[2] * 255))))
        return f"rgb({red}, {green}, {blue})"

    @staticmethod
    def _css_align_from_mode(*, align: int, fitz_module) -> str:
        if align == fitz_module.TEXT_ALIGN_LEFT:
            return "left"
        if align == fitz_module.TEXT_ALIGN_CENTER:
            return "center"
        if align == fitz_module.TEXT_ALIGN_JUSTIFY:
            return "justify"
        return "right"

    @staticmethod
    def _insert_hebrew_htmlbox(
        *,
        page,
        rect,
        text: str,
        font_size: float,
        color: tuple[float, float, float],
        font_file: str | None,
        scale_low: float,
        css_align: str,
    ) -> bool:
        if not text.strip():
            return True

        escaped = html.escape(text).replace("\n", "<br/>")
        css_rules: str | None = None
        font_family = "sans-serif"
        if font_file:
            safe_path = font_file.replace("\\", "/").replace("'", "\\'")
            css_rules = (
                "@font-face {"
                "font-family: PdfHebrewRender;"
                f"src: url('{safe_path}');"
                "}"
            )
            font_family = "'PdfHebrewRender'"

        color_css = TechnicalPDFTranslationPipeline._to_css_rgb(color)
        justify_tail = "text-align-last:right;" if css_align == "justify" else ""
        html_block = (
            "<div dir='rtl' "
            "style=\""
            f"font-family:{font_family};"
            f"font-size:{font_size:.2f}px;"
            f"color:{color_css};"
            f"text-align:{css_align};"
            f"{justify_tail}"
            "direction:rtl;"
            "line-height:1.16;"
            "white-space:pre-wrap;"
            "unicode-bidi:embed;"
            "margin:0;"
            "padding:0;"
            "width:100%;"
            "\">"
            f"{escaped}"
            "</div>"
        )

        spare_height, _scale_used = page.insert_htmlbox(
            rect,
            html_block,
            css=css_rules,
            scale_low=scale_low,
        )
        return spare_height >= 0

    @staticmethod
    def _insert_textbox_with_fallback(
        page,
        rect,
        text: str,
        fallback_text: str,
        font_size: float,
        fitz_module,
        font_name: str,
        font_file: str | None,
        color: tuple[float, float, float],
        align: int,
        registered_fonts: set[str],
    ) -> bool:
        has_hebrew_text = TechnicalPDFTranslationPipeline._contains_hebrew(text)
        if has_hebrew_text:
            css_align = TechnicalPDFTranslationPipeline._css_align_from_mode(
                align=align,
                fitz_module=fitz_module,
            )
            for min_scale in (0.8, 0.7, 0.58):
                if TechnicalPDFTranslationPipeline._insert_hebrew_htmlbox(
                    page=page,
                    rect=rect,
                    text=text,
                    font_size=font_size,
                    color=color,
                    font_file=font_file,
                    scale_low=min_scale,
                    css_align=css_align,
                ):
                    return True

            if fallback_text and fallback_text.strip() and fallback_text != text:
                fallback_has_hebrew = TechnicalPDFTranslationPipeline._contains_hebrew(fallback_text)
                if fallback_has_hebrew:
                    for min_scale in (0.8, 0.7, 0.58):
                        if TechnicalPDFTranslationPipeline._insert_hebrew_htmlbox(
                            page=page,
                            rect=rect,
                            text=fallback_text,
                            font_size=font_size,
                            color=color,
                            font_file=font_file,
                            scale_low=min_scale,
                            css_align=css_align,
                        ):
                            return False

            # Keep Hebrew rendering on the HTML path even in overflow cases,
            # because insert_textbox can regress mixed RTL/LTR alignment.
            final_ok = TechnicalPDFTranslationPipeline._insert_hebrew_htmlbox(
                page=page,
                rect=rect,
                text=text,
                font_size=font_size,
                color=color,
                font_file=font_file,
                scale_low=0.5,
                css_align=css_align,
            )
            return final_ok

        active_font = font_name
        if font_file and font_name not in registered_fonts:
            try:
                page.insert_font(fontname=font_name, fontfile=font_file)
                registered_fonts.add(font_name)
            except Exception as exc:
                if has_hebrew_text:
                    raise RuntimeError(
                        f"Failed to load Hebrew-capable font: {font_file}"
                    ) from exc
                # Fall back to built-in font only for non-Hebrew text.
                active_font = "helv"

        # If text does not fit the original box, step down font size to preserve layout.
        candidate_sizes = (
            font_size,
            font_size * 0.9,
            font_size * 0.8,
            font_size * 0.7,
            font_size * 0.6,
            max(5.0, font_size * 0.5),
        )
        primary_sizes = candidate_sizes[:4]
        tiny_sizes = candidate_sizes[4:]

        for size in primary_sizes:
            result = page.insert_textbox(
                rect,
                text,
                fontsize=size,
                fontname=active_font,
                align=align,
                color=color,
            )
            if result >= 0:
                return True

        # Keep source content visible if translated text cannot fit this box.
        if fallback_text and fallback_text.strip() and fallback_text != text:
            fallback_align = (
                fitz_module.TEXT_ALIGN_RIGHT
                if TechnicalPDFTranslationPipeline._contains_hebrew(fallback_text)
                else fitz_module.TEXT_ALIGN_LEFT
            )
            for size in candidate_sizes:
                result = page.insert_textbox(
                    rect,
                    fallback_text,
                    fontsize=size,
                    fontname=active_font,
                    align=fallback_align,
                    color=color,
                )
                if result >= 0:
                    return False

        for size in tiny_sizes:
            result = page.insert_textbox(
                rect,
                text,
                fontsize=size,
                fontname=active_font,
                align=align,
                color=color,
            )
            if result >= 0:
                return True

        # Final safety draw at the smallest size so content is not silently lost.
        page.insert_textbox(
            rect,
            text,
            fontsize=candidate_sizes[-1],
            fontname=active_font,
            align=align,
            color=color,
        )
        return False

    def _write_debug_report(
        self,
        *,
        debug_report_path: str,
        input_pdf_path: str,
        output_pdf_path: str,
        all_segments: list[PDFTextSegment],
        translations: list[SegmentTranslation],
        stats: dict[str, int],
    ) -> None:
        report = {
            "input_pdf": input_pdf_path,
            "output_pdf": output_pdf_path,
            "stats": stats,
            "segments": [asdict(segment) for segment in all_segments],
            "translations": [
                {
                    "page_index": item.segment.page_index,
                    "bbox": item.segment.bbox,
                    "source_text": item.segment.text,
                    "source_font": item.segment.font_name,
                    "source_color": item.segment.text_color,
                    "translated_text": item.translated_text,
                    "protected_terms": item.protected_terms,
                }
                for item in translations
            ],
        }

        path = Path(debug_report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
