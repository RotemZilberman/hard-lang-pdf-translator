from __future__ import annotations

import importlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from statistics import mean
from typing import Literal


SegmentKind = Literal["text", "code", "formula", "diagram", "ocr"]


CODE_HINT_RE = re.compile(
    r"\b(?:typedef|struct|union|enum|return|static|volatile|const|"
    r"include|define|pragma|asm|uintptr_t|size_t|NTSTATUS|"
    r"PDRIVER_OBJECT|PDEVICE_OBJECT|FILE_OBJECT|OBJECT_ATTRIBUTES)\b"
)
FORMULA_HINT_RE = re.compile(r"[=+\-*/^_]|\b(?:sin|cos|log|sum|prod)\b")
LISTING_HEADER_RE = re.compile(
    r"^\s*(?:listing|code|example|algorithm)\s+\d+(?:[-.:]\d+)*\b",
    flags=re.IGNORECASE,
)
FUNCTION_SIGNATURE_RE = re.compile(
    r"^\s*[A-Za-z_][\w\s\*]+\([^\)]*\)\s*(?:\{|;)?\s*$"
)
FUNCTION_HEADER_FRAGMENT_RE = re.compile(
    r"^\s*[A-Za-z_][\w\s\*]+\([^\)]*$"
)
KERNEL_TYPE_RE = re.compile(
    r"\b(?:NTSTATUS|PDRIVER_OBJECT|PDEVICE_OBJECT|FILE_OBJECT|OBJECT_ATTRIBUTES|"
    r"HANDLE|ULONG|DWORD|BOOLEAN|UNICODE_STRING)\b"
)
PROSE_SENTENCE_RE = re.compile(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}\s+[A-Za-z]{3,}")
COMMAND_LINE_RE = re.compile(
    r"^\s*[A-Za-z0-9_.-]+(?:\s+-{1,2}[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_./:=+-]+)*)+\s*$"
)
MODULE_INVOKE_RE = re.compile(
    r"\b[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+\b"
)
SCRIPT_FILE_RE = re.compile(r"\b[A-Za-z0-9_.-]+\.(?:py|sh|ps1|bat|cmd|exe|efi|sys)\b", flags=re.IGNORECASE)


def _load_optional_module(module_name: str):
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def _color_int_to_rgb(color_int: int | None) -> tuple[float, float, float]:
    if color_int is None:
        return (0.0, 0.0, 0.0)
    value = int(color_int)
    red = ((value >> 16) & 0xFF) / 255.0
    green = ((value >> 8) & 0xFF) / 255.0
    blue = (value & 0xFF) / 255.0
    return (red, green, blue)


@dataclass
class PDFTextSegment:
    page_index: int
    bbox: tuple[float, float, float, float]
    text: str
    kind: SegmentKind
    font_size: float
    font_name: str = ""
    text_color: tuple[float, float, float] = (0.0, 0.0, 0.0)


class SegmentClassifier:
    @staticmethod
    def _line_code_score(line: str) -> float:
        stripped = line.strip()
        if not stripped:
            return 0.0
        lower = stripped.lower()

        score = 0.0
        if stripped in {"{", "}", "};", "(" , ")"}:
            score += 0.9
        if stripped.startswith("#"):
            score += 0.8
        if stripped.endswith(";"):
            score += 0.65
        if "->" in stripped or "::" in stripped:
            score += 0.55
        if "{" in stripped or "}" in stripped:
            score += 0.45
        if FUNCTION_SIGNATURE_RE.match(stripped):
            score += 0.75
        if FUNCTION_HEADER_FRAGMENT_RE.match(stripped):
            score += 0.35
        if CODE_HINT_RE.search(stripped):
            score += 0.45
        if KERNEL_TYPE_RE.search(stripped):
            score += 0.55
        if re.search(r"\b(?:if|else|for|while|switch|case|return)\b", stripped):
            score += 0.4
        if "=" in stripped and any(op in stripped for op in ("+", "-", "*", "/", "&", "|")):
            score += 0.3
        if any(ch in stripped for ch in ("*", "&", "(", ")", "[", "]")):
            score += 0.2
        if stripped.startswith("[") and "]" in stripped[:10]:
            score += 0.55
            if ":" in stripped:
                score += 0.15
        if stripped.count("|") >= 2:
            score += 0.65
        if "0x" in lower:
            score += 0.45
        if COMMAND_LINE_RE.match(stripped):
            score += 0.95
        if SCRIPT_FILE_RE.search(stripped):
            score += 0.45
        if MODULE_INVOKE_RE.search(stripped) and re.search(r"\s-{1,2}[A-Za-z0-9_.-]+", stripped):
            score += 0.4

        tokens = stripped.split()
        if tokens:
            numeric_token_ratio = sum(
                1 for token in tokens if any(ch.isdigit() for ch in token)
            ) / len(tokens)
            if numeric_token_ratio >= 0.35 and any(sym in stripped for sym in "|[]="):
                score += 0.35

        symbol_ratio = sum(1 for ch in stripped if ch in "{}[]();<>#/*=&|!:+-") / max(
            1, len(stripped)
        )
        if symbol_ratio >= 0.1:
            score += 0.25

        if LISTING_HEADER_RE.match(stripped):
            score = max(0.0, score - 0.4)

        return score

    @staticmethod
    def is_probably_code_line(line: str) -> bool:
        return SegmentClassifier._line_code_score(line) >= 0.85

    @staticmethod
    def _code_line_ratio(text: str) -> tuple[int, int, float]:
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            return (0, 0, 0.0)
        code_lines = sum(1 for line in lines if SegmentClassifier.is_probably_code_line(line))
        return (code_lines, len(lines), code_lines / max(1, len(lines)))

    @staticmethod
    def classify(text: str, fonts: list[str]) -> SegmentKind:
        lowered_fonts = " ".join(fonts).casefold()
        if any(name in lowered_fonts for name in ("courier", "mono", "consolas")):
            return "code"

        if SegmentClassifier._looks_like_code(text):
            return "code"

        if SegmentClassifier._looks_like_formula(text):
            return "formula"

        return "text"

    @staticmethod
    def _looks_like_code(text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return False

        code_lines, total_lines, ratio = SegmentClassifier._code_line_ratio(stripped)
        if code_lines >= 3 and ratio >= 0.45:
            return True
        if total_lines >= 5 and code_lines >= 2 and ratio >= 0.35:
            return True

        # Guard against classifying long prose paragraphs as code.
        prose_like = (
            len(stripped.split()) >= 25
            and bool(PROSE_SENTENCE_RE.search(stripped))
            and ";" not in stripped
            and "{" not in stripped
            and "}" not in stripped
        )
        if prose_like and code_lines <= 1:
            return False

        symbols = "{}[]();<>#/*"
        symbol_ratio = sum(1 for ch in stripped if ch in symbols) / max(1, len(stripped))

        has_indentation = any(line.startswith((" ", "\t")) for line in stripped.splitlines())
        has_semicolons = ";" in stripped
        has_c_keywords = bool(CODE_HINT_RE.search(stripped))
        has_strong_markers = any(
            marker in stripped for marker in ("{", "}", "#include", "->", "::")
        )

        return (
            has_strong_markers
            or (has_indentation and (has_semicolons or has_c_keywords))
            or (has_semicolons and has_c_keywords and symbol_ratio >= 0.05)
        )

    @staticmethod
    def _looks_like_formula(text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return False

        operators = FORMULA_HINT_RE.findall(stripped)
        operator_ratio = len(operators) / max(1, len(stripped.split()))
        operator_char_ratio = sum(1 for ch in stripped if ch in "=+-*/^()") / max(
            1, len(stripped)
        )

        has_math_layout = any(token in stripped for token in ("<=", ">=", "!="))
        digit_ratio = sum(1 for ch in stripped if ch.isdigit()) / max(1, len(stripped))
        has_equation_signature = (
            "=" in stripped
            and any(op in stripped for op in ("/", "*", "+", "-", "(", ")"))
            and digit_ratio > 0.03
        )

        return (
            operator_ratio > 0.9
            or (has_math_layout and digit_ratio > 0.1)
            or has_equation_signature
            or (operator_char_ratio > 0.08 and digit_ratio > 0.03)
        )


class PDFSegmenter:
    def __init__(self, *, enable_ocr: bool = False, ocr_language: str = "eng") -> None:
        self.enable_ocr = enable_ocr
        self.ocr_language = ocr_language

    def extract_segments(self, pdf_path: str) -> list[PDFTextSegment]:
        fitz_module = _load_optional_module("fitz")
        if fitz_module is None:
            raise RuntimeError("PyMuPDF (fitz) is required for PDF segmentation")

        segments: list[PDFTextSegment] = []
        with fitz_module.open(pdf_path) as document:
            for page_index, page in enumerate(document):
                page_segments = self._extract_page_segments(page=page, page_index=page_index)
                self._postprocess_listing_code_zones(page_segments)
                if page_segments:
                    segments.extend(page_segments)
                    continue

                if self.enable_ocr:
                    segments.extend(self._extract_page_segments_with_ocr(page, page_index))

        return segments

    def _extract_page_segments(self, page, page_index: int) -> list[PDFTextSegment]:
        blocks = page.get_text("dict").get("blocks", [])
        page_segments: list[PDFTextSegment] = []

        for block in blocks:
            block_type = int(block.get("type", 0))
            bbox_raw = block.get("bbox", (0, 0, 0, 0))
            bbox = tuple(float(value) for value in bbox_raw)

            if block_type == 1:
                page_segments.append(
                    PDFTextSegment(
                        page_index=page_index,
                        bbox=bbox,
                        text="",
                        kind="diagram",
                        font_size=0.0,
                        font_name="",
                        text_color=(0.0, 0.0, 0.0),
                    )
                )
                continue

            if block_type != 0:
                continue

            lines = block.get("lines", [])
            text_lines: list[str] = []
            font_names: list[str] = []
            font_sizes: list[float] = []
            font_colors: list[int] = []

            for line in lines:
                spans = line.get("spans", [])
                line_text = "".join(str(span.get("text", "")) for span in spans).strip()
                if line_text:
                    text_lines.append(line_text)
                for span in spans:
                    font_names.append(str(span.get("font", "")))
                    try:
                        font_sizes.append(float(span.get("size", 10.0)))
                    except (TypeError, ValueError):
                        continue
                    try:
                        font_colors.append(int(span.get("color", 0)))
                    except (TypeError, ValueError):
                        continue

            text = "\n".join(text_lines).strip()
            if not text:
                continue

            kind = SegmentClassifier.classify(text=text, fonts=font_names)
            dominant_font = Counter(font_names).most_common(1)[0][0] if font_names else ""
            dominant_color = Counter(font_colors).most_common(1)[0][0] if font_colors else 0
            page_segments.append(
                PDFTextSegment(
                    page_index=page_index,
                    bbox=bbox,
                    text=text,
                    kind=kind,
                    font_size=mean(font_sizes) if font_sizes else 10.0,
                    font_name=dominant_font,
                    text_color=_color_int_to_rgb(dominant_color),
                )
            )

        return page_segments

    def _postprocess_listing_code_zones(self, page_segments: list[PDFTextSegment]) -> None:
        """Promote nearby segments to code when a 'Listing/Code/Example' header is detected."""
        if not page_segments:
            return

        ordered = sorted(
            range(len(page_segments)),
            key=lambda idx: (page_segments[idx].bbox[1], page_segments[idx].bbox[0]),
        )

        for pos, segment_index in enumerate(ordered):
            segment = page_segments[segment_index]
            if not self._is_listing_title_segment(segment.text):
                continue

            previous_bottom = segment.bbox[3]
            code_started = False
            for next_index in ordered[pos + 1 : pos + 13]:
                candidate = page_segments[next_index]
                if candidate.kind == "diagram":
                    break

                vertical_gap = max(0.0, candidate.bbox[1] - previous_bottom)
                previous_bottom = candidate.bbox[3]
                if vertical_gap > 70:
                    break

                if candidate.kind == "code":
                    code_started = True
                    continue

                if candidate.kind in {"formula"}:
                    if code_started:
                        break
                    continue

                if SegmentClassifier._looks_like_code(candidate.text) or self._looks_like_code_block_fragment(candidate.text):
                    candidate.kind = "code"
                    code_started = True
                    continue

                if code_started and self._is_strong_prose_segment(candidate.text):
                    break

                if not code_started and self._is_strong_prose_segment(candidate.text):
                    break

    @staticmethod
    def _is_listing_title_segment(text: str) -> bool:
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        return bool(LISTING_HEADER_RE.match(first_line))

    @staticmethod
    def _is_strong_prose_segment(text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return False
        if SegmentClassifier._looks_like_code(stripped):
            return False
        words = stripped.split()
        symbol_ratio = sum(1 for ch in stripped if ch in "{}[]();<>#/*=&|:+-") / max(
            1, len(stripped)
        )
        return len(words) >= 10 and symbol_ratio < 0.06 and bool(PROSE_SENTENCE_RE.search(stripped))

    @staticmethod
    def _looks_like_code_block_fragment(text: str) -> bool:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return False
        codeish = sum(1 for line in lines if SegmentClassifier.is_probably_code_line(line))
        return codeish >= 1 and (len(lines) <= 3 or codeish / max(1, len(lines)) >= 0.33)

    def _extract_page_segments_with_ocr(self, page, page_index: int) -> list[PDFTextSegment]:
        pytesseract_module = _load_optional_module("pytesseract")
        image_module = _load_optional_module("PIL.Image")
        if pytesseract_module is None or image_module is None:
            return []

        pixmap = page.get_pixmap(dpi=220, alpha=False)
        image = image_module.open(io.BytesIO(pixmap.tobytes("png")))
        data = pytesseract_module.image_to_data(
            image,
            lang=self.ocr_language,
            output_type=pytesseract_module.Output.DICT,
        )

        rows = len(data.get("text", []))
        grouped: dict[tuple[int, int, int], list[int]] = {}
        for index in range(rows):
            token = str(data["text"][index]).strip()
            if not token:
                continue
            key = (
                int(data.get("block_num", [0])[index]),
                int(data.get("par_num", [0])[index]),
                int(data.get("line_num", [0])[index]),
            )
            grouped.setdefault(key, []).append(index)

        if not grouped:
            return []

        scale_x = page.rect.width / max(1, pixmap.width)
        scale_y = page.rect.height / max(1, pixmap.height)

        segments: list[PDFTextSegment] = []
        for indices in grouped.values():
            words = [str(data["text"][idx]).strip() for idx in indices if str(data["text"][idx]).strip()]
            if not words:
                continue

            x0 = min(int(data["left"][idx]) for idx in indices) * scale_x
            y0 = min(int(data["top"][idx]) for idx in indices) * scale_y
            x1 = max(int(data["left"][idx]) + int(data["width"][idx]) for idx in indices) * scale_x
            y1 = max(int(data["top"][idx]) + int(data["height"][idx]) for idx in indices) * scale_y

            text = " ".join(words)
            segments.append(
                PDFTextSegment(
                    page_index=page_index,
                    bbox=(x0, y0, x1, y1),
                    text=text,
                    kind="ocr",
                    font_size=10.0,
                    font_name="OCR_DEFAULT",
                    text_color=(0.0, 0.0, 0.0),
                )
            )

        return segments


def is_translatable(segment: PDFTextSegment) -> bool:
    return segment.kind in {"text", "ocr"}
