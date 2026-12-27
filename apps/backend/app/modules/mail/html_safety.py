"""邮件 HTML 的最小白名单清理；远程图片、脚本、表单和跟踪内容不进入阅读窗。"""
from __future__ import annotations

import html
from html.parser import HTMLParser
from urllib.parse import urlparse

ALLOWED = {"b", "strong", "i", "em", "u", "s", "p", "br", "div", "span", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "a", "blockquote", "pre", "code", "hr"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "svg", "math", "form", "template"}


class MailHtmlSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.output: list[str] = []
        self.drop_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in DROP_WITH_CONTENT:
            self.drop_depth += 1
            return
        if self.drop_depth or tag not in ALLOWED:
            return
        if tag == "a":
            href = next((value for key, value in attrs if key == "href"), "")
            if urlparse(href).scheme in ("http", "https", "mailto"):
                self.output.append(f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer">')
            else:
                self.output.append("<a>")
        else:
            self.output.append(f"<{tag}>")

    def handle_startendtag(self, tag: str, attrs) -> None:
        if not self.drop_depth and tag in ALLOWED:
            self.output.append(f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in DROP_WITH_CONTENT:
            self.drop_depth = max(0, self.drop_depth - 1)
        elif not self.drop_depth and tag in ALLOWED and tag not in ("br", "hr"):
            self.output.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self.drop_depth:
            self.output.append(html.escape(data))


def sanitize_mail_html(value: str) -> str:
    parser = MailHtmlSanitizer()
    parser.feed(value or "")
    parser.close()
    return "".join(parser.output)


def text_to_mail_html(value: str) -> str:
    return f"<div>{html.escape(value or '').replace(chr(10), '<br>')}</div>"
