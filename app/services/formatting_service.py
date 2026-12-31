"""Safe rich-text formatting renderer for journal entries.

Escapes all HTML first so user input can never inject scripts (XSS-safe),
then renders lightweight formatting syntax (**bold**, *italic*, __underline__,
headings, quotes, and bullet lists) into clean HTML.
"""

from __future__ import annotations

import html
import re

from markupsafe import Markup


def _apply_inline(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__(.+?)__", r"<u>\1</u>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", text)
    return text


def render_safe_rich_text(raw_text: str) -> Markup:
    """Convert safe markdown-like diary text into escaped HTML Markup."""
    escaped = html.escape(raw_text or "")
    lines = escaped.splitlines()
    out: list[str] = []
    in_list = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            close_list()
            continue

        if stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                out.append('<ul class="diary-list">')
                in_list = True
            out.append(f"<li>{_apply_inline(stripped[2:])}</li>")
        elif stripped.startswith("### "):
            close_list()
            out.append(f"<h4>{_apply_inline(stripped[4:])}</h4>")
        elif stripped.startswith("## "):
            close_list()
            out.append(f"<h3>{_apply_inline(stripped[3:])}</h3>")
        elif stripped.startswith("&gt; "):
            close_list()
            out.append(f'<blockquote class="diary-quote">{_apply_inline(stripped[5:])}</blockquote>')
        else:
            close_list()
            out.append(f"<p>{_apply_inline(stripped)}</p>")

    close_list()
    return Markup("\n".join(out))
