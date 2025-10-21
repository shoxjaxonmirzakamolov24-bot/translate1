```markdown
# Telegram PDF Translator Bot (EN/RU → UZ)

This Telegram bot accepts PDF files in English or Russian and produces a translated PDF in Uzbek (page order preserved). It extracts text from each PDF page, translates the text (page-by-page) and creates a new PDF containing the translated text.

Important notes and limitations
- This translates text only. Images, complex layouts, annotations, fonts and exact positioning are not preserved.
- Very large PDFs (many pages, or scanned PDFs with OCR required) can be slow and memory/CPU intensive.
- For scanned PDFs (images), you must run OCR first — this bot does not perform OCR.
- The translation uses MarianMT models (Helsinki-NLP). Quality is generally good for simple documents but may vary for specialized terminology.
- The output PDF uses a system font if available. For best Uzbek character coverage install DejaVu Sans (or another Unicode TTF) on the host.

Requirements
- Python 3.9+
- A Telegram bot token (from @BotFather)
- Recommended system font: DejaVuSans (optional but recommended)

Quick start
1. Create and activate a virtualenv:
   python -m venv venv
   source venv/bin/activate

2. Install dependencies:
   pip install -r requirements.txt

3. Set your bot token in the environment:
   export BOT_TOKEN="123456:ABC-DEF..."

4. (Optional) Install DejaVuSans for better Unicode coverage:
   On Debian/Ubuntu:
     sudo apt-get install fonts-dejavu-core

5. Run the bot:
   python bot_translate.py

Usage
- Send a PDF to the bot. The bot will reply with a translated PDF (pages with text translated to Uzbek).
```