"""安全的办公文档、PDF、图片与文本内容提取，不执行宏或嵌入程序。"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

MAX_EXTRACTED_CHARS = 2_000_000
TEXT_EXTENSIONS = {"txt", "md", "csv", "json", "log", "yml", "yaml", "xml", "js", "ts", "py", "css", "sql", "html", "htm"}


@dataclass
class ExtractionResult:
    text: str
    method: str
    status: str
    message: str = ""
    page_count: int = 0


class _HtmlText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self.hidden += 1
        if tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template") and self.hidden:
            self.hidden -= 1
        if tag in ("p", "div", "tr", "li", "h1", "h2", "h3", "h4", "section", "article"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _html_text(raw: bytes) -> str:
    parser = _HtmlText()
    parser.feed(_decode(raw))
    return " ".join("".join(parser.parts).split())


def extract_document(path: Path, original_name: str) -> ExtractionResult:
    ext = Path(original_name).suffix.lower().lstrip(".")
    try:
        if ext in TEXT_EXTENSIONS:
            text = _html_text(path.read_bytes()) if ext in ("html", "htm") else _decode(path.read_bytes())
            return ExtractionResult(text[:MAX_EXTRACTED_CHARS], "html" if ext in ("html", "htm") else "text", "ready")
        if ext == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            parts = []
            for index, page in enumerate(reader.pages[:200]):
                page_text = (page.extract_text() or "").strip()
                if page_text:
                    parts.append(f"\n[第 {index + 1} 页]\n{page_text}")
            text = "\n".join(parts).strip()
            message = "" if text else "PDF 已保存；未检测到文本层，可能是扫描件，需要 OCR 才能全文检索"
            return ExtractionResult(text[:MAX_EXTRACTED_CHARS], "pdf", "ready" if text else "partial", message, len(reader.pages))
        if ext == "docx":
            from docx import Document

            document = Document(str(path))
            parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
            for table in document.tables:
                for row in table.rows:
                    parts.append("\t".join(cell.text for cell in row.cells))
            return ExtractionResult("\n".join(parts)[:MAX_EXTRACTED_CHARS], "docx", "ready")
        if ext in ("xlsx", "xlsm"):
            from openpyxl import load_workbook

            workbook = load_workbook(str(path), read_only=True, data_only=True)
            parts = []
            for sheet in workbook.worksheets[:20]:
                parts.append(f"\n[工作表] {sheet.title}")
                for row in sheet.iter_rows(max_row=5000, values_only=True):
                    values = ["" if value is None else str(value) for value in row]
                    if any(values):
                        parts.append("\t".join(values))
            workbook.close()
            return ExtractionResult("\n".join(parts)[:MAX_EXTRACTED_CHARS], "xlsx", "ready")
        if ext == "xls":
            import xlrd

            workbook = xlrd.open_workbook(str(path))
            parts = []
            for sheet in workbook.sheets():
                parts.append(f"\n[工作表] {sheet.name}")
                for row_index in range(min(sheet.nrows, 5000)):
                    parts.append("\t".join(str(sheet.cell_value(row_index, col)) for col in range(sheet.ncols)))
            return ExtractionResult("\n".join(parts)[:MAX_EXTRACTED_CHARS], "xls", "ready")
        if ext == "pptx":
            from pptx import Presentation

            presentation = Presentation(str(path))
            parts = []
            for index, slide in enumerate(presentation.slides, start=1):
                parts.append(f"\n[幻灯片 {index}]")
                for shape in slide.shapes:
                    if hasattr(shape, "text") and shape.text.strip():
                        parts.append(shape.text)
                    if getattr(shape, "has_table", False):
                        for row in shape.table.rows:
                            parts.append("\t".join(cell.text for cell in row.cells))
            return ExtractionResult("\n".join(parts)[:MAX_EXTRACTED_CHARS], "pptx", "ready")
        if ext in ("png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp"):
            try:
                import pytesseract
                from PIL import Image
            except ImportError:
                return ExtractionResult("", "image", "partial", "图片已保存；未安装 OCR，不能全文检索，但仍可预览原图")
            try:
                pytesseract.get_tesseract_version()
                with Image.open(path) as image:
                    try:
                        text = pytesseract.image_to_string(image, lang="chi_sim+eng")
                    except pytesseract.TesseractError:
                        text = pytesseract.image_to_string(image, lang="eng")
                return ExtractionResult(text[:MAX_EXTRACTED_CHARS], "ocr", "ready" if text.strip() else "partial", "" if text.strip() else "图片已保存；OCR 未识别到文字")
            except (OSError, pytesseract.TesseractNotFoundError):
                return ExtractionResult("", "image", "partial", "图片已保存；未安装 OCR，不能全文检索，但仍可预览原图")
        if ext in ("doc", "ppt"):
            return ExtractionResult("", "legacy-office", "partial", "旧版 Office 已保存；需要 LibreOffice 转换后才能全文检索")
        return ExtractionResult("", "binary", "partial", "该格式暂不支持正文解析，原件仍可打开")
    except Exception as exc:
        return ExtractionResult("", "error", "failed", f"正文解析失败：{str(exc)[:350]}")
