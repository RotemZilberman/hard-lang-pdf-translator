from __future__ import annotations

import argparse
import json
from pathlib import Path

from technical_pdf_translator import PipelineConfig, TechnicalPDFTranslationPipeline


def parse_seed_terms(raw_terms: str, seed_file: str | None) -> list[str]:
    terms: list[str] = []

    if raw_terms.strip():
        terms.extend(term.strip() for term in raw_terms.split(",") if term.strip())

    if seed_file:
        seed_path = Path(seed_file)
        payload = seed_path.read_text(encoding="utf-8")

        if seed_path.suffix.lower() == ".json":
            parsed = json.loads(payload)
            if isinstance(parsed, list):
                terms.extend(str(item).strip() for item in parsed if str(item).strip())
            elif isinstance(parsed, dict):
                values = parsed.get("terms", [])
                if isinstance(values, list):
                    terms.extend(str(item).strip() for item in values if str(item).strip())
        else:
            terms.extend(line.strip() for line in payload.splitlines() if line.strip())

    return sorted(set(terms), key=lambda term: (len(term), term.casefold()))


def validate_optional_path(path_value: str | None, label: str) -> None:
    if not path_value:
        return
    if not Path(path_value).exists():
        raise FileNotFoundError(f"{label} does not exist: {path_value}")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Translate technical PDFs to Hebrew while preserving atomic English terms "
            "(kprobe, VFS, Scheduler, etc.) and keeping page layout intact."
        )
    )
    parser.add_argument("input_pdf", help="Path to source PDF")
    parser.add_argument("output_pdf", help="Path to translated PDF")

    parser.add_argument("--source-lang", default="en", help="Source language code")
    parser.add_argument("--target-lang", default="he", help="Target language code")
    parser.add_argument(
        "--glossary",
        default="technical_glossary.json",
        help="Persistent glossary JSON path",
    )
    parser.add_argument(
        "--cache",
        default="translation_cache.json",
        help="Persistent translation cache JSON path",
    )
    parser.add_argument(
        "--seed-terms",
        default="",
        help="Comma-separated initial protected terms",
    )
    parser.add_argument(
        "--seed-terms-file",
        default=None,
        help="Text or JSON file with additional protected terms",
    )

    parser.add_argument("--llm-model", default=None, help="Optional LLM model for term detection")
    parser.add_argument(
        "--llm-base-url",
        default=None,
        help="OpenAI-compatible base URL (for Gemini/OpenRouter/OpenAI, etc.)",
    )
    parser.add_argument(
        "--llm-api-key",
        default=None,
        help="Optional API key (if omitted, value from --llm-api-key-env is used)",
    )
    parser.add_argument(
        "--llm-api-key-env",
        default="OPENAI_API_KEY",
        help="Environment variable used when --llm-api-key is not provided",
    )

    parser.add_argument(
        "--enable-ocr",
        action="store_true",
        help="Enable OCR fallback for scanned PDFs",
    )
    parser.add_argument(
        "--ocr-language",
        default="eng",
        help="Tesseract OCR language code (used only when --enable-ocr is set)",
    )
    parser.add_argument(
        "--debug-report",
        default=None,
        help="Optional JSON debug report with segment mapping and term decisions",
    )
    parser.add_argument(
        "--remove-images",
        action="store_true",
        help="Redact images together with translated text (disabled by default)",
    )
    parser.add_argument(
        "--font-family-mode",
        default="auto",
        choices=["auto", "sans", "serif", "mono"],
        help="Typography strategy for inserted translated text",
    )
    parser.add_argument(
        "--hebrew-font-regular",
        default=None,
        help="Path to a Hebrew-capable regular font file (ttf/otf)",
    )
    parser.add_argument(
        "--hebrew-font-serif",
        default=None,
        help="Path to a Hebrew-capable serif font file (ttf/otf)",
    )
    parser.add_argument(
        "--hebrew-font-mono",
        default=None,
        help="Path to a Hebrew-capable monospace font file (ttf/otf)",
    )
    parser.add_argument(
        "--translator-max-retries",
        type=int,
        default=3,
        help="Maximum retry attempts per Google translation request",
    )
    parser.add_argument(
        "--translator-retry-backoff-seconds",
        type=float,
        default=0.8,
        help="Initial backoff delay for retrying translation requests",
    )
    parser.add_argument(
        "--translator-max-chars-per-request",
        type=int,
        default=3200,
        help="Max characters per translation request before chunking",
    )
    parser.add_argument(
        "--enable-bidi-marks",
        action="store_true",
        help="Insert Unicode BiDi marks around mixed RTL/LTR text (off by default)",
    )
    parser.add_argument(
        "--enable-term-shielding",
        action="store_true",
        help="Protect selected technical terms with placeholders before translation (off by default)",
    )

    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    validate_optional_path(args.hebrew_font_regular, "--hebrew-font-regular")
    validate_optional_path(args.hebrew_font_serif, "--hebrew-font-serif")
    validate_optional_path(args.hebrew_font_mono, "--hebrew-font-mono")

    seed_terms = parse_seed_terms(args.seed_terms, args.seed_terms_file)

    config = PipelineConfig(
        source_lang=args.source_lang,
        target_lang=args.target_lang,
        glossary_path=args.glossary,
        cache_path=args.cache,
        llm_model=args.llm_model,
        llm_base_url=args.llm_base_url,
        llm_api_key=args.llm_api_key,
        llm_api_key_env=args.llm_api_key_env,
        enable_ocr=args.enable_ocr,
        ocr_language=args.ocr_language,
        seed_terms=seed_terms,
        preserve_images=not args.remove_images,
        font_family_mode=args.font_family_mode,
        hebrew_font_regular=args.hebrew_font_regular,
        hebrew_font_serif=args.hebrew_font_serif,
        hebrew_font_mono=args.hebrew_font_mono,
        translator_max_retries=args.translator_max_retries,
        translator_retry_backoff_seconds=args.translator_retry_backoff_seconds,
        translator_max_chars_per_request=args.translator_max_chars_per_request,
        enable_bidi_marks=args.enable_bidi_marks,
        enable_term_shielding=args.enable_term_shielding,
    )

    pipeline = TechnicalPDFTranslationPipeline(config)
    stats = pipeline.translate_pdf(
        input_pdf_path=args.input_pdf,
        output_pdf_path=args.output_pdf,
        debug_report_path=args.debug_report,
    )

    print("Translation completed")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
