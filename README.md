# Technical PDF Translator - Hebrew Edition

> **Specifically designed for English → Hebrew technical document translation with automatic Hebrew font support and Google Translate integration**

A production-ready multi-stage translation pipeline for complex technical PDFs while preserving atomic English terms. Optimized for Hebrew with built-in support for RTL text, BiDi marks, and Hebrew font auto-discovery.

## 🎯 Key Features

- ✅ **Hebrew-Optimized**: Full RTL support, automatic Hebrew font detection & embedding (20+ font candidates)
- ✅ **Google Translate Integration**: Uses Google's free public endpoint - no API key required!
- ✅ **Technical Terms Preservation**: Keeps critical terms like `Interrupt`, `Scheduler`, `kprobe`, `VFS` in English
- ✅ **Smart Zone Detection**: Automatically identifies and preserves code blocks, formulas, and diagrams
- ✅ **Layout-Preserving**: Reinjects translated Hebrew text into original PDF coordinates
- ✅ **Cost-Efficient**: Free Google public endpoint with persistent translation cache
- ✅ **Zero Secrets**: Works with Google's public endpoint - no credentials needed!
- ✅ **Structured Output**: Generated PDFs maintain visual styling (fonts, colors, sizes) from originals

## 🚀 Quick Start

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/technical-pdf-translator.git
cd technical-pdf-translator

# Install in development mode
pip install -e .

# Or install normally
pip install .

# For development with testing tools
pip install -e ".[dev]"
```

### Basic Usage

```bash
# Simplest case - translate English PDF to Hebrew
python technical_pdf_translate.py input_en.pdf output_he.pdf

# With translation cache (speeds up repeated translations)
python technical_pdf_translate.py input_en.pdf output_he.pdf \
  --cache translation_cache.json

# With custom Hebrew fonts
python technical_pdf_translate.py input_en.pdf output_he.pdf \
  --hebrew-font-regular /path/to/font.ttf
```

### Command Line Interface

```bash
python technical_pdf_translate.py --help
```

## 🔐 Google Translate - No Credentials Needed!

This project uses **Google's free public translation endpoint** (`translate.googleapis.com`) - **no API key, credentials, or authentication required**!

### Why This Works

- ✅ Zero credentials to manage
- ✅ No authentication errors  
- ✅ Free for reasonable usage volume
- ✅ Perfect for internal technical document translation
- ✅ Built-in retry/backoff for rate limiting

### Translation Behavior

- Automatic chunking for large documents (3200 char default)
- Persistent cache prevents repeated requests
- Retry logic with exponential backoff
- Graceful fallback if translation fails

### If You Need Higher Rate Limits

If you exceed free tier limits, you can optionally:
- Set up [Google Cloud Translation API](https://cloud.google.com/translate/docs/setup/setup-overview) (paid)
- Use `--llm-api-key-env` for AI-powered term extraction
- Increase cache reuse to avoid redundant requests

## 📋 Pipeline Architecture

### Stage 1: Semantic Term Analysis
- Hybrid detector: heuristics + optional LLM extraction
- Identifies terms that must remain in English
- Smart glossary memory across documents

### Stage 2: Token Shielding
- Optional (`--enable-term-shielding`): protects difficult identifiers and paths
- Sentinel token transformation before translation, automatic restoration
- Disabled by default to preserve fluency

### Stage 3: Google Translate Translation
- **Public endpoint** (no credentials) - `translate.googleapis.com`
- Persistent cache prevents repeated requests
- Automatic chunking for long technical segments (3200 char default)
- Retry/backoff with configurable parameters

### Stage 4: Layout-Preserving PDF Rendering
- Intelligent zone classification (code, formula, prose, etc.)
- Redacts only translatable text boxes
- Preserves code/formulas/diagrams verbatim
- Auto-discovers and embeds Hebrew fonts from system paths
- Maintains visual styling (font family, size, color)
- BiDi marks for proper Hebrew+English text mixing (optional)

## 📁 Project Structure

```
technical-pdf-translator/
├── README.md                      # This file
├── setup.py                       # Python package setup
├── pyproject.toml                 # PEP 518 build config
├── requirements.txt               # Core dependencies
├── technical_pdf_translate.py     # CLI entrypoint
├── technical_pdf_translator/      # Main package
│   ├── __init__.py
│   ├── analysis.py               # Term detection & glossary
│   ├── glossary.py               # Persistent glossary store
│   ├── pipeline.py               # Main orchestrator
│   ├── segmentation.py           # PDF block extraction & classification
│   ├── shielding.py              # Token shield logic
│   └── translation.py            # Google translation + cache
├── tests/                         # Test suite
│   └── test_technical_pdf_translator.py
├── technical_glossary.json        # Technical term dictionary
└── translation_cache.json         # Translation cache
```

## 🛠️ Advanced Usage

### With Glossary for Consistent Terminology

```bash
python technical_pdf_translate.py input.pdf output.pdf \
  --glossary technical_glossary.json \
  --cache translation_cache.json
```

### With AI-Powered Term Analysis (Optional)

```bash
python technical_pdf_translate.py input.pdf output.pdf \
  --llm-model gpt-4o-mini \
  --llm-base-url https://api.openai.com/v1 \
  --llm-api-key-env OPENAI_API_KEY \
  --cache translation_cache.json
```

### Full Example with Hebrew Font Customization

```bash
python technical_pdf_translate.py input.pdf output_he.pdf \
  --target-lang he \
  --glossary technical_glossary.json \
  --cache translation_cache.json \
  --enable-term-shielding \
  --hebrew-font-regular /path/to/NotoSansHebrew-Regular.ttf \
  --hebrew-font-serif /path/to/NotoSerifHebrew-Regular.ttf \
  --hebrew-font-mono /path/to/NotoSansMono-Regular.ttf \
  --translator-max-retries 4 \
  --translator-retry-backoff-seconds 0.8 \
  --translator-max-chars-per-request 3200 \
  --debug-report pipeline_report.json
```

## 📊 Configuration Reference

### Translation Parameters
- `--target-lang`: Target language code (default: `he` for Hebrew)
- `--cache`: Path to translation cache JSON (speeds up repeated translations)
- `--glossary`: Path to technical glossary JSON
- `--translator-max-retries`: Retry attempts for failed requests (default: 3)
- `--translator-retry-backoff-seconds`: Backoff multiplier (default: 0.8)
- `--translator-max-chars-per-request`: Chunk size limit (default: 3200)

### Hebrew-Specific Options
- `--hebrew-font-regular`: Path to regular Hebrew font file
- `--hebrew-font-serif`: Path to serif Hebrew font file
- `--hebrew-font-mono`: Path to monospace Hebrew font file
- `--enable-bidi-marks`: Add BiDi marks for mixed Hebrew/English text (optional)
- `--font-family-mode`: Font detection mode (`auto` or `exact`)

### Optional AI Features
- `--enable-term-shielding`: Protect difficult identifiers
- `--llm-model`: AI model for term analysis
- `--llm-base-url`: AI API base URL
- `--llm-api-key-env`: Environment variable for AI API key

## 🧪 Testing & Development

### Install Development Tools

```bash
pip install -e ".[dev]"
```

### Run Tests

```bash
pytest tests/ -v --cov=technical_pdf_translator
```

### Format Code

```bash
black technical_pdf_translator/ tests/
isort technical_pdf_translator/ tests/
```

### Check Code Quality

```bash
flake8 technical_pdf_translator/ tests/
mypy technical_pdf_translator/
```

## 🎨 Hebrew Font Stack

The project automatically searches for Hebrew fonts on:
- macOS: `/Library/Fonts`, `~/Library/Fonts`, `/System/Library/Fonts`
- Linux: `/usr/share/fonts`, `~/.fonts`, `/usr/local/share/fonts`

Supported font families (20+ candidates):
- Noto Sans Hebrew (recommended)
- Noto Serif Hebrew
- Arial Hebrew
- Times Hebrew
- Courier New Hebrew
- Calibri
- And many more...

## 🔄 Translation Cache

Translation results are cached to prevent redundant Google Translate API calls:

```json
{
  "version": 1,
  "items": {
    "v3:en:he:Technical term": "טרמין טכני"
  }
}
```

Clear cache with:
```bash
rm translation_cache.json
```

## 📦 Persistent Databases

- **Glossary** (`technical_glossary.json`): Stable technical term memory across documents
- **Translation Cache** (`translation_cache.json`): Translated segment memory for speed

## 🔗 Dependencies Overview

- **PyMuPDF (fitz)**: High-performance PDF parsing and rendering
- **httpx**: Modern async-ready HTTP client for Google Translate calls
- **Standard Library**: json, hashlib, argparse, pathlib

## 📄 License

MIT License - see LICENSE file for details

## 🤝 Contributing

Contributions are welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## 💡 Tips & Tricks

### Speeding Up Translation
- Reuse `translation_cache.json` across runs
- Use `--glossary technical_glossary.json` for consistent terms
- Cache translates instantly on second run

### Hebrew Output Quality
- Explicitly specify Hebrew fonts: `--hebrew-font-regular`, `--hebrew-font-serif`
- Use `--enable-term-shielding` for code-heavy documents
- Test with small documents first

### Troubleshooting
- No credentials needed - Google endpoint works automatically
- If rate limited, increase retry count: `--translator-max-retries 5`
- Check individual chunk translation: use smaller `--translator-max-chars-per-request`

---

**Made with ❤️ for Hebrew technical documentation**

Questions? [Open an issue](https://github.com/yourusername/technical-pdf-translator/issues)
