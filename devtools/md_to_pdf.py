"""把 Markdown 转成中文 PDF（weasyprint + markdown），用于生成中期报告。

用法：
    python devtools/md_to_pdf.py docs/MIDTERM_REPORT.md <小组名>_智能体赛道_中期报告.pdf
"""

from __future__ import annotations

import sys
from pathlib import Path

import markdown
from weasyprint import HTML

CSS = """
@page { size: A4; margin: 2.2cm 2cm; }
body {
  font-family: "Noto Sans CJK SC", "Noto Serif CJK SC", sans-serif;
  font-size: 11pt; line-height: 1.7; color: #1a1a1a;
}
h1 { font-size: 20pt; text-align: center; border-bottom: 2px solid #333; padding-bottom: 8px; }
h2 { font-size: 14pt; margin-top: 20px; border-left: 4px solid #2c5f8d; padding-left: 8px; }
h3 { font-size: 12pt; margin-top: 14px; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; }
th, td { border: 1px solid #999; padding: 5px 8px; font-size: 10pt; }
th { background: #eef3f8; }
code { font-family: "Noto Sans Mono CJK SC", monospace; font-size: 9.5pt; }
blockquote { border-left: 3px solid #aaa; color: #555; padding-left: 10px; margin: 8px 0; }
ul, ol { margin: 6px 0 6px 20px; }
"""


def convert(md_path: Path, pdf_path: Path) -> None:
    text = md_path.read_text(encoding="utf-8")
    html_body = markdown.markdown(
        text, extensions=["tables", "fenced_code", "sane_lists"]
    )
    full = f'<html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{html_body}</body></html>'
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=full).write_pdf(str(pdf_path))
    print(f"生成 PDF: {pdf_path} ({pdf_path.stat().st_size} bytes)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("用法: python devtools/md_to_pdf.py <input.md> <output.pdf>")
        raise SystemExit(1)
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
