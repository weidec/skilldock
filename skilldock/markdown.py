"""A small, dependency-free, HTML-safe Markdown renderer for skill files.

It covers the constructs used by Agent Skills: headings, paragraphs, lists,
fenced code, tables, block quotes, rules and inline emphasis/code/links.
Everything is escaped first; only explicitly allowed link schemes survive.
Unknown syntax degrades to readable escaped text rather than raw HTML.
"""

from __future__ import annotations

import html
import re

_FENCE_RE = re.compile(r"^\s*(```+|~~~+)\s*([\w.+-]*)\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_UL_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_HR_RE = re.compile(r"^\s*((\*\s*){3,}|(-\s*){3,}|(_\s*){3,})$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_SAFE_SCHEMES = ("http://", "https://", "mailto:")


def _inline(text: str) -> str:
    """Render inline markdown after escaping. Code spans are protected first."""
    placeholders: list[str] = []

    def hold(fragment: str) -> str:
        placeholders.append(fragment)
        return f"\x00{len(placeholders) - 1}\x00"

    def code_span(match: re.Match[str]) -> str:
        return hold(f"<code>{html.escape(match.group(1).strip())}</code>")

    text = re.sub(r"`([^`\n]+)`", code_span, text)

    def link(match: re.Match[str]) -> str:
        label = match.group(1)
        url = match.group(2).strip()
        if url.startswith("<") and url.endswith(">"):
            url = url[1:-1]
        low = url.lower()
        if low.startswith(_SAFE_SCHEMES):
            # The paragraph was HTML-escaped before inline parsing, so undo
            # that once, then escape for the attribute exactly once.
            url = html.unescape(url)
            return (
                f'<a href="{html.escape(url, quote=True)}" target="_blank" '
                f'rel="noopener noreferrer">{label}</a>'
            )
        # ``url`` is already HTML-escaped here; show it as plain text only.
        return f"{label} ({url})"

    # Escape everything, then apply emphasis. Link syntax survives escaping
    # because the characters used by markdown are not HTML-special.
    text = html.escape(text, quote=False)
    text = re.sub(r"\[([^\]\n]+)\]\(([^)\s]+(?:\s+[^)]*)?)\)", link, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"~~(.+?)~~", r"<del>\1</del>", text)
    for index, fragment in enumerate(placeholders):
        text = text.replace(f"\x00{index}\x00", fragment)
    return text


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells: list[str] = []
    buf: list[str] = []
    escaped = False
    in_code = False
    for ch in stripped:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
            buf.append(ch)
        elif ch == "`":
            in_code = not in_code
            buf.append(ch)
        elif ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    cells.append("".join(buf).strip())
    return cells


def render_markdown(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        fence = _FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)[0]
            lang = re.sub(r"[^\w+-]", "", fence.group(2))
            i += 1
            code: list[str] = []
            while i < n and not re.match(r"^\s*" + re.escape(marker) + r"{3,}\s*$", lines[i]):
                code.append(lines[i])
                i += 1
            i += 1  # closing fence (or EOF)
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code))}</code></pre>")
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            out.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            i += 1
            continue

        if _HR_RE.match(line):
            out.append("<hr>")
            i += 1
            continue

        # Table: header row followed by a separator row.
        if "|" in line and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
            header = _split_table_row(line)
            aligns: list[str] = []
            for cell in _split_table_row(lines[i + 1]):
                c = cell.strip()
                if c.startswith(":") and c.endswith(":"):
                    aligns.append("center")
                elif c.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_split_table_row(lines[i]))
                i += 1
            parts = ['<div class="table-wrap"><table><thead><tr>']
            for idx, cell in enumerate(header):
                align = aligns[idx] if idx < len(aligns) else "left"
                parts.append(f'<th style="text-align:{align}">{_inline(cell)}</th>')
            parts.append("</tr></thead><tbody>")
            for row in rows:
                parts.append("<tr>")
                for idx in range(len(header)):
                    cell = row[idx] if idx < len(row) else ""
                    align = aligns[idx] if idx < len(aligns) else "left"
                    parts.append(f'<td style="text-align:{align}">{_inline(cell)}</td>')
                parts.append("</tr>")
            parts.append("</tbody></table></div>")
            out.append("".join(parts))
            continue

        if line.lstrip().startswith(">"):
            quote: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                quote.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(f"<blockquote>{render_markdown(chr(10).join(quote))}</blockquote>")
            continue

        if _UL_RE.match(line) or _OL_RE.match(line):
            ordered = bool(_OL_RE.match(line))
            start_number = int(_OL_RE.match(line).group(2)) if ordered else 1
            if ordered and start_number != 1:
                open_tag, close_tag = f'<ol start="{start_number}">', "</ol>"
            else:
                open_tag, close_tag = ("<ol>", "</ol>") if ordered else ("<ul>", "</ul>")
            items: list[str] = []
            while i < n:
                current = lines[i]
                m = _OL_RE.match(current) if ordered else _UL_RE.match(current)
                if not m:
                    break
                content = m.group(3) if ordered else m.group(2)
                i += 1
                # Continuation lines indented under the item.
                while i < n and lines[i].strip() and (
                    lines[i].startswith("  ") or lines[i].startswith("\t")
                ) and not _UL_RE.match(lines[i]) and not _OL_RE.match(lines[i]):
                    content += " " + lines[i].strip()
                    i += 1
                items.append(f"<li>{_inline(content)}</li>")
            out.append(f"{open_tag}{''.join(items)}{close_tag}")
            continue

        paragraph: list[str] = []
        while i < n:
            current = lines[i]
            if not current.strip():
                break
            if paragraph and (
                _FENCE_RE.match(current)
                or _HEADING_RE.match(current)
                or _HR_RE.match(current)
                or _UL_RE.match(current)
                or _OL_RE.match(current)
                or current.lstrip().startswith(">")
                or ("|" in current and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]))
            ):
                break
            paragraph.append(current.strip())
            i += 1
        if paragraph:
            out.append(f"<p>{_inline(' '.join(paragraph))}</p>")
        else:  # defensive: always make progress
            out.append(f"<p>{_inline(line.strip())}</p>")
            i += 1
    return "\n".join(out)
