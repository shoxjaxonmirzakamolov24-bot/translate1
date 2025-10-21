"""
translator.py

Provides utilities to:
- detect whether page text is predominantly Russian (Cyrillic) or English (Latin),
- translate text from English or Russian into Uzbek using MarianMT models,
- assemble translated page texts into a PDF.

The module caches loaded models/tokenizers to avoid re-loading for every page.
"""
from typing import List, Dict
import os
import logging

from transformers import MarianMTModel, MarianTokenizer
import torch

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

# Map short language code -> Helsinki-NLP model name for translating -> uz
MODEL_MAP = {
    "en": "Helsinki-NLP/opus-mt-en-uz",
    "ru": "Helsinki-NLP/opus-mt-ru-uz",
}

# model cache
_model_cache: Dict[str, Dict[str, object]] = {}

# Try registering a Unicode font for better Uzbek support
def _register_fonts():
    # Common path for DejaVu on many Linux distributions
    dejavu_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/local/share/fonts/DejaVuSans.ttf",
    ]
    for p in dejavu_paths:
        if os.path.exists(p):
            try:
                pdfmetrics.registerFont(TTFont("DejaVuSans", p))
                logger.info("Registered DejaVuSans from %s", p)
                return "DejaVuSans"
            except Exception as e:
                logger.exception("Failed to register DejaVuSans: %s", e)
    # fallback to Helvetica (limited Unicode)
    logger.warning("DejaVuSans not found; falling back to Helvetica (may lack some glyphs).")
    return "Helvetica"


DEFAULT_FONT = _register_fonts()


def detect_lang_from_text(text: str) -> str:
    """
    Heuristic detection: if the text contains any Cyrillic character, treat as Russian 'ru',
    otherwise 'en'. This is simple but effective for the typical EN/RU PDFs.
    """
    if not text:
        return "en"
    for ch in text:
        # Cyrillic block ranges
        if "\u0400" <= ch <= "\u04FF" or "\u0500" <= ch <= "\u052F":
            return "ru"
    return "en"


def _get_model_and_tok(src: str):
    """
    Load and cache model+tokenizer for given source language -> Uzbek.
    Returns (tokenizer, model, device).
    """
    if src not in MODEL_MAP:
        raise ValueError(f"Unsupported source language: {src}")
    if src in _model_cache:
        return _model_cache[src]["tokenizer"], _model_cache[src]["model"], _model_cache[src]["device"]

    model_name = MODEL_MAP[src]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    logger.info("Loading model %s on device %s", model_name, device)
    tokenizer = MarianTokenizer.from_pretrained(model_name)
    model = MarianMTModel.from_pretrained(model_name)
    model.to(device)
    _model_cache[src] = {"tokenizer": tokenizer, "model": model, "device": device}
    return tokenizer, model, device


def _chunk_text_for_tokenizer(text: str, tokenizer, max_tokens: int = 512) -> List[str]:
    """
    Chunk text roughly by paragraphs/newlines so that each chunk's tokenized length fits within max_tokens.
    Returns a list of string chunks suitable for batch translation.
    """
    paragraphs = [p for p in text.splitlines() if p.strip() != ""]
    if not paragraphs:
        return [text]

    chunks = []
    current = []
    current_len = 0
    for p in paragraphs:
        token_len = len(tokenizer.encode(p, add_special_tokens=False))
        # If a single paragraph exceeds limit, we still include it as its own chunk (model will truncate if too long)
        if current_len + token_len <= max_tokens or not current:
            current.append(p)
            current_len += token_len
        else:
            chunks.append("\n".join(current))
            current = [p]
            current_len = token_len
    if current:
        chunks.append("\n".join(current))
    return chunks


def translate_text(text: str, src_lang: str) -> str:
    """
    Translate `text` from src_lang ('en' or 'ru') into Uzbek 'uz'.
    Uses MarianMT Helsinki-NLP models. Returns the translated string.

    This function handles chunking and merges chunk translations.
    """
    if not text or not text.strip():
        return ""

    tokenizer, model, device = _get_model_and_tok(src_lang)
    # Some Marian models have modest max length — keep chunks conservative
    max_tokens = min(512, tokenizer.model_max_length - 10) if tokenizer.model_max_length else 512
    chunks = _chunk_text_for_tokenizer(text, tokenizer, max_tokens=max_tokens)

    translations = []
    for chunk in chunks:
        inputs = tokenizer(chunk, return_tensors="pt", padding=True, truncation=True).to(device)
        with torch.no_grad():
            translated = model.generate(**inputs, max_length=1024)
        outs = tokenizer.batch_decode(translated, skip_special_tokens=True)
        translations.append(outs[0])
    return "\n".join(translations)


def pages_texts_to_pdf(pages_texts: List[str], output_path: str, font_name: str = DEFAULT_FONT):
    """
    Create a PDF from a list of strings (one string per original PDF page).
    Each page in pages_texts is rendered into one or more pages in the output PDF depending on length.
    """
    page_width, page_height = A4
    margin = 20 * mm
    usable_width = page_width - 2 * margin
    usable_height = page_height - 2 * margin

    font_size = 12
    leading = font_size * 1.2

    c = canvas.Canvas(output_path, pagesize=A4)
    try:
        c.setFont(font_name, font_size)
    except Exception:
        # fallback
        c.setFont("Helvetica", font_size)

    for page_text in pages_texts:
        if not page_text or not page_text.strip():
            # blank page
            c.showPage()
            continue

        # Split page_text into paragraphs (preserve blank lines as paragraph separators)
        paragraphs = page_text.split("\n")
        # Build a list of wrapped lines for this page
        lines = []
        for para in paragraphs:
            if para.strip() == "":
                lines.append("")  # preserve blank line
            else:
                wrapped = simpleSplit(para, font_name, font_size, usable_width)
                if not wrapped:
                    lines.append("")
                else:
                    lines.extend(wrapped)

        # Render lines and create new PDF pages when needed
        y = page_height - margin
        text_lines_per_page = int(usable_height // leading)
        line_index = 0
        while line_index < len(lines):
            y = page_height - margin
            # draw up to text_lines_per_page lines
            for _ in range(text_lines_per_page):
                if line_index >= len(lines):
                    break
                line = lines[line_index]
                # drawString expects x,y where y is baseline
                c.drawString(margin, y - leading, line)
                y -= leading
                line_index += 1
            c.showPage()
    c.save()