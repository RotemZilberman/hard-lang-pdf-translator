# Technical PDF Translation Pipeline (EN -> HE)

This module implements a multi-stage translation pipeline for complex technical PDFs while preserving atomic English terms.

## What It Solves

- Translates English technical manuals to Hebrew.
- Preserves critical technical terms (for example: `Interrupt`, `Scheduler`, `kprobe`, `VFS`) in English.
- Skips non-translatable zones (code, formulas, diagrams).
- Re-injects translated text back into original PDF coordinates.
- Adds RTL/BiDi marks so Hebrew layout remains readable with embedded English terms.

## Pipeline Stages

1. Semantic term analysis
- Hybrid detector: heuristics + optional LLM extraction.
- Identifies terms that must remain in English.

2. Token shielding
- Optional (`--enable-term-shielding`) for difficult identifiers and paths.
- Protected terms are transformed into internal sentinel tokens before translation and restored afterward.
- Disabled by default because over-shielding can reduce fluency in long prose paragraphs.

3. Low-cost translation
- Uses Google public endpoint (`translate.googleapis.com`) per text segment.
- Uses persistent cache to avoid repeated requests.
- Uses retry/backoff and automatic chunking for long technical segments.

4. Layout-preserving PDF rendering
- Segments PDF text blocks and classifies zones.
- Redacts only translatable text boxes and inserts Hebrew text in the same bounding boxes.
- Leaves code/formula/diagram zones untouched.
- Detects code listings with line-level scoring and listing-title propagation (for example `Listing 2-4`).
- Preserves code lines verbatim inside mixed blocks and translates only prose lines.
- Preserves images in-place by default.
- Skips translated text reinjection when a text box strongly overlaps an image zone.
- Copies source visual style signals (font family profile, size, and text color) for more book-like output.
- Auto-discovers Hebrew-capable fonts on common macOS/Linux paths and embeds them to avoid `?` glyph fallback.
- Maintains a broad Hebrew font stack (20+ candidates across sans/serif/mono) and auto-selects the best replacement per source font style (regular/bold/italic, serif/sans/mono).
- BiDi marks are disabled by default to avoid visible tofu boxes in some fonts; use `--enable-bidi-marks` if needed.

## Files

- `technical_pdf_translator/pipeline.py`: orchestrator
- `technical_pdf_translator/analysis.py`: protected term detection
- `technical_pdf_translator/shielding.py`: token shield logic
- `technical_pdf_translator/segmentation.py`: block extraction/classification
- `technical_pdf_translator/translation.py`: Google translation + cache
- `technical_pdf_translator/glossary.py`: persistent glossary store
- `technical_pdf_translate.py`: CLI entrypoint

## Run

```bash
python technical_pdf_translate.py input.pdf output_hebrew.pdf \
  --target-lang he \
  --glossary technical_glossary.json \
  --cache translation_cache.json \
  --enable-ocr \
  --enable-term-shielding \
  --font-family-mode auto \
  --hebrew-font-regular /path/to/NotoSansHebrew-Regular.ttf \
  --hebrew-font-serif /path/to/NotoSerifHebrew-Regular.ttf \
  --hebrew-font-mono /path/to/NotoSansMono-Regular.ttf \
  --translator-max-retries 4 \
  --translator-retry-backoff-seconds 0.8 \
  --translator-max-chars-per-request 3200 \
  --debug-report pipeline_report.json
```

Optional LLM for smarter term extraction:

```bash
python technical_pdf_translate.py input.pdf output_hebrew.pdf \
  --llm-model gpt-4.1-mini \
  --llm-base-url https://api.openai.com/v1 \
  --llm-api-key-env OPENAI_API_KEY
```

## Persistent Databases

- Glossary (`technical_glossary.json`): stable technical term memory across documents.
- Cache (`translation_cache.json`): translated segment memory for speed and cost savings.

## AI Usage (Optional)

- AI is used only in semantic term analysis (`technical_pdf_translator/analysis.py`) when `--llm-model` and a valid key are provided.
- Without an AI key, the pipeline still works using heuristic term detection + glossary memory + token shielding + Google translation.

## Font Notes

- For best Hebrew output quality, explicitly pass font files:
  - `--hebrew-font-regular`
  - `--hebrew-font-serif`
  - `--hebrew-font-mono`
- If omitted, the pipeline attempts automatic discovery of Hebrew-capable fonts.
