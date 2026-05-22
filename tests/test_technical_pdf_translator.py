from __future__ import annotations

from pathlib import Path

from technical_pdf_translator.analysis import ProtectedTermAnalyzer
from technical_pdf_translator.glossary import TechnicalGlossaryStore
from technical_pdf_translator.pipeline import PipelineConfig, TechnicalPDFTranslationPipeline
from technical_pdf_translator.segmentation import (
    PDFSegmenter,
    PDFTextSegment,
    SegmentClassifier,
)
from technical_pdf_translator.shielding import TokenShielder


def test_token_shield_and_restore_handles_plural() -> None:
    text = (
        "The Scheduler handles tasks, all Schedulers use a run queue, "
        "the Scheduler's policy is strict, and VFSes are critical."
    )
    shielder = TokenShielder()

    shielded = shielder.shield_terms(text, ["Scheduler", "run queue", "VFS"])

    scheduler_token = next(token for token, term in shielded.token_to_term.items() if term == "Scheduler")
    run_queue_token = next(token for token, term in shielded.token_to_term.items() if term == "run queue")
    vfs_token = next(token for token, term in shielded.token_to_term.items() if term == "VFS")

    assert scheduler_token in shielded.text
    assert f"{scheduler_token}s" in shielded.text
    assert f"{scheduler_token}'s" in shielded.text
    assert run_queue_token in shielded.text
    assert f"{vfs_token}es" in shielded.text

    translated_like_text = shielded.text.replace("handles", "מטפל").replace("tasks", "משימות")
    restored = shielded.restore(translated_like_text)

    assert "Scheduler" in restored
    assert "Schedulers" in restored
    assert "Scheduler's" in restored
    assert "VFSes" in restored
    assert "run queue" in restored


def test_glossary_persists_and_matches_longest_term(tmp_path: Path) -> None:
    glossary_path = tmp_path / "glossary.json"
    store = TechnicalGlossaryStore(glossary_path)

    store.upsert_terms(["VFS", "Virtual File System", "kprobe"])
    store.save()

    reloaded = TechnicalGlossaryStore(glossary_path)
    reloaded.load()

    matches = reloaded.terms_for_text("The Virtual File System (VFS) uses kprobe hooks")
    assert matches[0] == "Virtual File System"
    assert "VFS" in matches
    assert "kprobe" in matches


def test_segment_classifier_detects_code() -> None:
    code_text = "static int irq_handler(void) {\n    if (x > 0) {\n        return 1;\n    }\n}"
    assert SegmentClassifier.classify(code_text, ["Courier"]) == "code"


def test_segment_classifier_detects_formula() -> None:
    formula_text = "latency = (cycles / frequency) * 1000"
    assert SegmentClassifier.classify(formula_text, ["TimesNewRoman"]) == "formula"


def test_protected_term_analyzer_detects_identifiers_and_acronyms() -> None:
    analyzer = ProtectedTermAnalyzer(seed_terms=["kprobe"], llm_backend=None)
    text = "Use kprobe and VFS with read_inode and io_submit in the scheduler path."

    terms = analyzer.detect_protected_terms(text, existing_terms=[])

    assert "kprobe" in terms
    assert "VFS" in terms
    assert "read_inode" in terms
    assert "io_submit" in terms


def test_protected_term_analyzer_filters_generic_noise_terms() -> None:
    analyzer = ProtectedTermAnalyzer(seed_terms=[], llm_backend=None)
    text = "PR registers are configured correctly and known policies apply in this region."

    terms = analyzer.detect_protected_terms(text, existing_terms=["register", "known", "PR", "BOOT"])

    assert "PR" in terms
    assert "register" not in terms
    assert "known" not in terms
    assert "BOOT" not in terms


def test_protected_term_analyzer_rejects_verb_slash_terms() -> None:
    analyzer = ProtectedTermAnalyzer(seed_terms=[], llm_backend=None)
    text = "Adding/modifying a DXE driver is risky when firmware signing is disabled."

    terms = analyzer.detect_protected_terms(text, existing_terms=["Adding/modifying", "DXE"])

    assert "DXE" in terms
    assert "Adding/modifying" not in terms


def test_protected_term_analyzer_shielding_is_conservative() -> None:
    analyzer = ProtectedTermAnalyzer(seed_terms=[], llm_backend=None)

    assert analyzer.should_shield_term("bootmgfw.efi")
    assert analyzer.should_shield_term("chipsec_main")
    assert not analyzer.should_shield_term("BIOS")
    assert not analyzer.should_shield_term("UEFI")


def test_protected_term_analyzer_term_matching_uses_boundaries() -> None:
    analyzer = ProtectedTermAnalyzer(seed_terms=["ROM"], llm_backend=None)
    text = "This sentence uses the word from many times."

    terms = analyzer.detect_protected_terms(text, existing_terms=["ROM"])

    assert "ROM" not in terms


def test_protected_term_analyzer_works_without_llm_key() -> None:
    analyzer = ProtectedTermAnalyzer.from_env(
        llm_model="gpt-4.1-mini",
        llm_base_url="https://api.openai.com/v1",
        llm_api_key=None,
        llm_api_key_env="THIS_ENV_DOES_NOT_EXIST",
        seed_terms=["Interrupt"],
    )
    terms = analyzer.detect_protected_terms("Interrupt handling in VFS", existing_terms=[])
    assert "Interrupt" in terms
    assert "VFS" in terms


def test_line_classifier_handles_listing_style_code_line() -> None:
    code_line = "NTSTATUS __stdcall SetHookOnSystemRoot(PDRIVER_OBJECT DriverObject,"
    prose_line = "The malware first tries to obtain a handle to the special system file."

    assert SegmentClassifier.is_probably_code_line(code_line)
    assert not SegmentClassifier.is_probably_code_line(prose_line)


def test_listing_zone_promotion_marks_following_segments_as_code() -> None:
    segments = [
        PDFTextSegment(
            page_index=0,
            bbox=(10.0, 10.0, 550.0, 24.0),
            text="Listing 2-4: Hooking the filesystem device driver stack",
            kind="text",
            font_size=10.0,
        ),
        PDFTextSegment(
            page_index=0,
            bbox=(10.0, 28.0, 560.0, 62.0),
            text="NTSTATUS __stdcall SetHookOnSystemRoot(PDRIVER_OBJECT DriverObject,\nint **HookParams)",
            kind="text",
            font_size=10.0,
        ),
        PDFTextSegment(
            page_index=0,
            bbox=(10.0, 64.0, 560.0, 110.0),
            text="{\nif (Status < 0 )\nreturn Status;\n}",
            kind="text",
            font_size=10.0,
        ),
        PDFTextSegment(
            page_index=0,
            bbox=(10.0, 126.0, 560.0, 170.0),
            text="The malware first tries to obtain a handle to the special system file SystemRoot.",
            kind="text",
            font_size=10.0,
        ),
    ]

    segmenter = PDFSegmenter()
    segmenter._postprocess_listing_code_zones(segments)

    assert segments[1].kind == "code"
    assert segments[2].kind == "code"
    assert segments[3].kind == "text"


def test_segment_classifier_keeps_long_prose_as_text() -> None:
    prose = (
        "We can check whether BIOS protection bits are enabled and effective by using "
        "a platform for security assessment named Chipsec, developed and open sourced "
        "by the Intel Security Center of Excellence."
    )
    assert SegmentClassifier.classify(prose, ["NewBaskerville-Roman"]) == "text"


def test_mask_code_lines_detects_mixed_blocks() -> None:
    mixed = (
        "NTSTATUS __stdcall SetHookOnSystemRoot(PDRIVER_OBJECT DriverObject,\n"
        "int **HookParams)\n"
        "{\n"
        "return Status;\n"
        "}\n"
        "The malware first tries to obtain a handle to the special system file SystemRoot."
    )

    masked = TechnicalPDFTranslationPipeline._mask_code_lines_for_translation(mixed)
    assert masked.code_line_count >= 4
    assert masked.prose_line_count >= 1
    assert "-CODELINE_" in masked.masked_text


def test_line_classifier_marks_chipsec_table_line_as_code() -> None:
    line = "[x][ Module: BIOS Region Write Protection"
    assert SegmentClassifier.is_probably_code_line(line)


def test_line_classifier_marks_command_line_as_code() -> None:
    line = "chipsec_main.py -m common.bios_wp"
    assert SegmentClassifier.is_probably_code_line(line)


def test_unwrap_prose_lines_removes_hyphen_line_wraps() -> None:
    lines = [
        "they offer some flex-",
        "ibility for configuring specific BIOS regions",
        "with the ability to read or",
        "write policies.",
    ]
    merged = TechnicalPDFTranslationPipeline._unwrap_prose_lines(lines)
    assert merged == (
        "they offer some flexibility for configuring specific BIOS regions "
        "with the ability to read or write policies."
    )


def test_prepare_text_for_fitz_rendering_keeps_logical_hebrew() -> None:
    logical = "פרק 15 בדיקה טקסט בעברית עם BIOS"
    prepared = TechnicalPDFTranslationPipeline._prepare_text_for_fitz_rendering(logical)
    assert prepared == logical


def test_prepare_text_for_fitz_rendering_prefixes_rlm_for_latin_lead() -> None:
    mixed = "PRx SPI טווחים מוגנים"
    prepared = TechnicalPDFTranslationPipeline._prepare_text_for_fitz_rendering(mixed)
    assert prepared.startswith("\u200f")


def test_normalize_mixed_script_spacing() -> None:
    text = "הBIOS והPRregisterים נבדקו מולchipsec"
    normalized = TechnicalPDFTranslationPipeline._normalize_mixed_script_spacing(text)
    assert normalized == "ה-BIOS וה-PRregisterים נבדקו מול chipsec"


def test_format_segment_text_merges_wrapped_prose() -> None:
    pipeline = TechnicalPDFTranslationPipeline(PipelineConfig(target_lang="en"))
    text = "line one-\ncontinued\nline three\nreturn Status;\nline four"

    formatted = pipeline._format_segment_text_preserving_code(text, protected_terms=[])

    assert formatted == "line onecontinued line three\nreturn Status;\nline four"


def test_should_justify_hebrew_block_for_long_prose() -> None:
    text = (
        "הפסקה הראשונה כוללת טקסט עברי ארוך עם מספר מילים משמעותי כדי לדמות פסקת ספר.\n"
        "הפסקה השנייה ממשיכה את אותו רעיון ומוסיפה עוד מילים כדי לעבור את סף היישור."
    )
    assert TechnicalPDFTranslationPipeline._should_justify_hebrew_block(text, "text")


def test_should_not_justify_short_hebrew_heading() -> None:
    heading = "בדיקות עבור סיביות הגנה"
    assert not TechnicalPDFTranslationPipeline._should_justify_hebrew_block(heading, "text")


def test_classify_hebrew_candidate_profile() -> None:
    assert TechnicalPDFTranslationPipeline._classify_hebrew_candidate_profile("/tmp/Courier New.ttf") == "mono"
    assert TechnicalPDFTranslationPipeline._classify_hebrew_candidate_profile("/tmp/Times New Roman.ttf") == "serif"
    assert TechnicalPDFTranslationPipeline._classify_hebrew_candidate_profile("/tmp/Microsoft Sans Serif.ttf") == "sans"
    assert TechnicalPDFTranslationPipeline._classify_hebrew_candidate_profile("/tmp/Arial Unicode.ttf") == "sans"
