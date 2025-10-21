"""
bot_translate.py

Telegram bot that:
- receives a PDF,
- extracts text page-by-page,
- detects per-page language (simple heuristic),
- translates English/Russian pages into Uzbek,
- assembles a translated PDF and sends it back to the user.

Usage:
- Set BOT_TOKEN in environment (or a .env file).
- Run the script: python bot_translate.py
"""
import os
import asyncio
import tempfile
import logging

from dotenv import load_dotenv
from telegram import Update, InputFile
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from pypdf import PdfReader

from translator import detect_lang_from_text, translate_text, pages_texts_to_pdf

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is required")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Send me a PDF in English or Russian and I'll translate it into Uzbek (text only)."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc:
        await update.message.reply_text("No document found.")
        return

    filename = doc.file_name or "file.pdf"
    if not filename.lower().endswith(".pdf"):
        await update.message.reply_text("Please send a PDF file (filename must end with .pdf).")
        return

    tmp_dir = tempfile.mkdtemp(prefix="pdftrans_")
    input_path = os.path.join(tmp_dir, filename)
    file = await context.bot.get_file(doc.file_id)
    await update.message.reply_text("Downloading PDF...")
    await file.download_to_drive(input_path)

    size_mb = os.path.getsize(input_path) / (1024 * 1024)
    if size_mb > 200:
        await update.message.reply_text(
            f"PDF is {size_mb:.1f} MB which may be slow to process. I'll still try."
        )

    await update.message.reply_text("Extracting text and translating page-by-page... This may take some time.")

    try:
        reader = PdfReader(input_path)
    except Exception as e:
        logger.exception("Failed to open PDF")
        await update.message.reply_text(f"Failed to open PDF: {e}")
        cleanup(tmp_dir)
        return

    total_pages = len(reader.pages)
    translated_pages = []
    # We'll translate page-by-page to keep memory reasonable
    loop = asyncio.get_running_loop()
    for idx in range(total_pages):
        try:
            page = reader.pages[idx]
            raw_text = page.extract_text() or ""
            if not raw_text.strip():
                translated_pages.append("")  # keep blank page spot
                await update.message.reply_text(f"Page {idx+1}/{total_pages}: no selectable text, left blank.")
                continue
            src = detect_lang_from_text(raw_text)
            await update.message.reply_text(f"Page {idx+1}/{total_pages}: detected {src}, translating...")
            # run translation in executor to avoid blocking event loop
            translated = await loop.run_in_executor(None, translate_text, raw_text, src)
            translated_pages.append(translated)
        except Exception as e:
            logger.exception("Failed processing page %d", idx+1)
            translated_pages.append("")
            await update.message.reply_text(f"Failed to translate page {idx+1}: {e}")

    await update.message.reply_text("Assembling translated PDF...")
    output_path = os.path.join(tmp_dir, os.path.splitext(filename)[0] + "_uz.pdf")
    try:
        # run pdf writing in executor
        await loop.run_in_executor(None, pages_texts_to_pdf, translated_pages, output_path)
    except Exception as e:
        logger.exception("Failed to generate output PDF")
        await update.message.reply_text(f"Failed to generate output PDF: {e}")
        cleanup(tmp_dir)
        return

    await update.message.reply_text("Sending translated PDF...")
    try:
        with open(output_path, "rb") as f:
            await update.message.reply_document(document=InputFile(f, filename=os.path.basename(output_path)))
    except Exception as e:
        logger.exception("Failed to send translated PDF")
        await update.message.reply_text(f"Failed to send translated PDF: {e}")

    await update.message.reply_text("Done. Cleaning up.")
    cleanup(tmp_dir)


def cleanup(tmp_dir: str):
    try:
        for name in os.listdir(tmp_dir):
            path = os.path.join(tmp_dir, name)
            try:
                os.remove(path)
            except Exception:
                pass
        os.rmdir(tmp_dir)
    except Exception:
        pass


def main():
    application = ApplicationBuilder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    logger.info("Translator bot starting...")
    application.run_polling()


if __name__ == "__main__":
    main()