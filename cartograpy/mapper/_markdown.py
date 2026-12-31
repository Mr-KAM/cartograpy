"""A small Markdown to HTML converter for WebApp text blocks (no dependency).

Handles headings, paragraphs, bold, italics, inline code, links, images, bullet and
numbered lists, block quotes, horizontal rules and fenced code blocks. Raw HTML is
escaped, so text from data cannot inject markup.
"""
from __future__ import annotations

import html
from typing import Optional
import re

_INLINE = [
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)"), r'<img src="\2" alt="\1" class="my-3 rounded-xl">'),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)"), r'<a href="\2" target="_blank" rel="noopener">\1</a>'),
    (re.compile(r"\*\*([^*]+)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![*\w])\*([^*]+)\*(?![*\w])"), r"<em>\1</em>"),
    (re.compile(r"(?<![_\w])_([^_]+)_(?![_\w])"), r"<em>\1</em>"),
]


def _inline(text: str) -> str:
    out = html.escape(text, quote=False)
    for pat, rep in _INLINE:
        out = pat.sub(rep, out)
    # links and images: only web, mail and data addresses
    return re.sub(r'(href|src)="(?!https?:|mailto:|data:image/|#|\.{0,2}/)[^"]*"', r'\1="#"', out)


def to_html(text: str) -> str:
    lines = text.strip("\n").splitlines()
    out: list[str] = []
    para: list[str] = []
    lst: Optional[tuple[str, list[str]]] = None
    code: Optional[list[str]] = None

    def flush_para():
        if para:
            out.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()

    def flush_list():
        nonlocal lst
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{tag}>")
            lst = None

    for raw in lines:
        line = raw.rstrip()
        if code is not None:
            if line.startswith("```"):
                out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
                code = None
            else:
                code.append(raw)
            continue
        if line.startswith("```"):
            flush_para(); flush_list(); code = []
            continue
        if not line.strip():
            flush_para(); flush_list()
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            flush_para(); flush_list()
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2))}</h{n}>")
            continue
        if re.match(r"^\s*([-*_])\s*\1\s*\1[\s\1]*$", line):
            flush_para(); flush_list(); out.append("<hr>")
            continue
        m = re.match(r"^\s*(?:[-*+]|(\d+)[.)])\s+(.*)", line)
        if m:
            flush_para()
            tag = "ol" if m.group(1) else "ul"
            if not lst or lst[0] != tag:
                flush_list()
                lst = (tag, [])
            lst[1].append(m.group(2))
            continue
        if line.startswith(">"):
            flush_para(); flush_list()
            out.append("<blockquote>" + _inline(line.lstrip("> ")) + "</blockquote>")
            continue
        if lst and raw.startswith(("  ", "\t")):
            lst[1][-1] += " " + line.strip()
            continue
        flush_list()
        para.append(line.strip())
    if code is not None:
        out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
    flush_para(); flush_list()
    return "\n".join(out)
