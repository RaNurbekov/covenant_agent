"""
Извлечение текста из PDF — самодостаточная версия для covenant_project,
без зависимости от других проектов. OCR-fallback здесь не нужен: документы
датасета представляют собой обычный текстовый PDF, поэтому достаточно
голого fitz.
"""

import fitz  # PyMuPDF


def extract_pdf_text(pdf_path: str) -> str:
    doc = fitz.open(pdf_path)
    try:
        return "\n".join(page.get_text("text") for page in doc)
    finally:
        doc.close()
