#!/usr/bin/env python3
"""Generate a full-fidelity PDF from a markdown guide in docs/."""

from __future__ import annotations

import argparse
import sys
from io import BytesIO
from pathlib import Path

import markdown
from xhtml2pdf import pisa

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MD = ROOT / "docs" / "Anti-Bot-Session-Testing-Guide.md"

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <style>
    @page {{
      size: A4;
      margin: 1.4cm 1.2cm;
      @frame footer_frame {{
        -pdf-frame-content: footer_content;
        bottom: 0.5cm;
        margin-left: 1.2cm;
        margin-right: 1.2cm;
        height: 1cm;
      }}
    }}
    body {{
      font-family: Helvetica, Arial, sans-serif;
      font-size: 10pt;
      line-height: 1.45;
      color: #111;
    }}
    h1 {{
      font-size: 20pt;
      border-bottom: 2px solid #333;
      padding-bottom: 6px;
      margin-top: 0;
    }}
    h2 {{
      font-size: 14pt;
      margin-top: 20px;
      margin-bottom: 8px;
      color: #1a1a1a;
      page-break-after: avoid;
    }}
    h3 {{
      font-size: 11.5pt;
      margin-top: 14px;
      margin-bottom: 6px;
      page-break-after: avoid;
    }}
    p {{
      margin: 6px 0;
    }}
    strong {{
      font-weight: bold;
    }}
    code {{
      font-family: Courier, monospace;
      font-size: 8.5pt;
      background-color: #f4f4f4;
      padding: 1px 3px;
    }}
    pre {{
      font-family: Courier, monospace;
      font-size: 7.5pt;
      background-color: #f4f4f4;
      border: 1px solid #ccc;
      padding: 8px;
      margin: 8px 0;
      white-space: pre-wrap;
      word-wrap: break-word;
      page-break-inside: avoid;
    }}
    pre code {{
      background: transparent;
      padding: 0;
    }}
    table {{
      border-collapse: collapse;
      width: 100%;
      margin: 10px 0 14px 0;
      font-size: 8.5pt;
      page-break-inside: avoid;
    }}
    th, td {{
      border: 1px solid #888;
      padding: 5px 6px;
      vertical-align: top;
      text-align: left;
      word-wrap: break-word;
    }}
    th {{
      background-color: #e8e8e8;
      font-weight: bold;
    }}
    hr {{
      border: none;
      border-top: 1px solid #bbb;
      margin: 16px 0;
    }}
    ul, ol {{
      margin: 6px 0 8px 20px;
      padding: 0;
    }}
    li {{
      margin-bottom: 4px;
    }}
    em {{
      font-style: italic;
      color: #333;
    }}
    #footer_content {{
      font-size: 8pt;
      color: #666;
      text-align: center;
      font-style: italic;
    }}
  </style>
</head>
<body>
{body}
<div id="footer_content">
  {footer}
</div>
</body>
</html>
"""


def md_to_html(md_text: str, *, footer: str) -> str:
    body = markdown.markdown(
        md_text,
        extensions=[
            "tables",
            "fenced_code",
            "nl2br",
            "sane_lists",
            "smarty",
        ],
    )
    return HTML_TEMPLATE.format(body=body, footer=footer)


def html_to_pdf(html: str, output_path: Path) -> bool:
    with open(output_path, "wb") as pdf_file:
        result = pisa.CreatePDF(
            src=BytesIO(html.encode("utf-8")),
            dest=pdf_file,
            encoding="utf-8",
        )
    return not result.err


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert a markdown guide to PDF")
    parser.add_argument(
        "markdown",
        nargs="?",
        type=Path,
        default=DEFAULT_MD,
        help="Input markdown file",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output PDF path (default: same name as input with .pdf)",
    )
    parser.add_argument(
        "--footer",
        default="Web Acquisition Platform - Scraping Platform",
        help="PDF footer text",
    )
    args = parser.parse_args()

    md_path = args.markdown
    pdf_path = args.output or md_path.with_suffix(".pdf")

    if not md_path.is_file():
        print(f"ERROR: markdown not found: {md_path}", file=sys.stderr)
        return 1

    html = md_to_html(md_path.read_text(encoding="utf-8"), footer=args.footer)
    if not html_to_pdf(html, pdf_path):
        print("ERROR: PDF generation failed", file=sys.stderr)
        return 1

    print(f"Wrote {pdf_path} ({pdf_path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
