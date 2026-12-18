"""Pure helpers for the Issue Explorer Word Explorer."""

from __future__ import annotations

import html
import re
from collections import Counter
from typing import Any
from urllib.parse import quote

from nlp.topics import ID_STOPWORDS

WORD_RE = re.compile(r"[A-Za-zÀ-ÿ]+")


def _matches(text: str, query: str, whole_word: bool) -> list[re.Match[str]]:
    if not query:
        return []
    pattern = re.escape(query)
    if whole_word:
        pattern = rf"(?<!\w){pattern}(?!\w)"
    return list(re.finditer(pattern, text, flags=re.IGNORECASE))


def top_words(
    articles: list[dict[str, Any]],
    *,
    min_articles: int = 2,
    min_word_len: int = 4,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Return words ranked by how many articles mention them."""
    article_hits: Counter[str] = Counter()
    total_hits: Counter[str] = Counter()
    for article in articles:
        text = f"{article.get('title') or ''} {article.get('body') or ''}".lower()
        words = {
            word
            for word in WORD_RE.findall(text)
            if len(word) >= min_word_len and word not in ID_STOPWORDS
        }
        for word in words:
            article_hits[word] += 1
        for word in WORD_RE.findall(text):
            if len(word) >= min_word_len and word not in ID_STOPWORDS:
                total_hits[word] += 1
    ranked = [
        {"word": word, "articles": count, "occurrences": total_hits[word]}
        for word, count in article_hits.items()
        if count >= min_articles
    ]
    ranked.sort(key=lambda item: (-item["articles"], -item["occurrences"], item["word"]))
    return ranked[: max(0, limit)]


def highlight_html(text: str, query: str, whole_word: bool = False) -> str:
    """HTML-escape text and wrap matches in <mark class='cr-hl'>."""
    matches = _matches(text, query.strip(), whole_word)
    if not matches:
        return html.escape(text)
    parts: list[str] = []
    cursor = 0
    for match in matches:
        parts.append(html.escape(text[cursor : match.start()]))
        parts.append(f"<mark class='cr-hl'>{html.escape(match.group(0))}</mark>")
        cursor = match.end()
    parts.append(html.escape(text[cursor:]))
    return "".join(parts)


def text_fragment_url(url: str, excerpt: str) -> str:
    """Append a Chrome text-fragment directive that scrolls to the excerpt."""
    if not url:
        return ""
    base = url.split("#", 1)[0]
    cleaned = " ".join(excerpt.split())
    if not cleaned:
        return base
    encoded = quote(cleaned, safe="").replace("-", "%2D")
    return f"{base}#:~:text={encoded}"


def _make_excerpts(
    text: str,
    query: str,
    whole_word: bool,
    *,
    max_excerpts: int,
    context_chars: int,
) -> list[dict[str, str]]:
    matches = _matches(text, query.strip(), whole_word)
    if not matches:
        return []
    excerpts: list[dict[str, str]] = []
    last_end = -1
    for match in matches:
        if len(excerpts) >= max_excerpts:
            break
        if match.start() < last_end:
            continue
        start = max(0, match.start() - context_chars)
        end = min(len(text), match.end() + context_chars)
        if start > 0:
            space = text.find(" ", start, match.start())
            if space != -1:
                start = space + 1
        if end < len(text):
            space = text.rfind(" ", match.end(), end)
            if space != -1:
                end = space
        snippet = text[start:end].strip()
        if start > 0:
            snippet = "…" + snippet
        if end < len(text):
            snippet = snippet + "…"
        excerpts.append({"text": snippet, "url": text_fragment_url("", snippet)})
        last_end = end
    return excerpts


def search_topic_articles(
    articles: list[dict[str, Any]],
    query: str,
    *,
    whole_word: bool = False,
    max_excerpts: int = 3,
    context_chars: int = 120,
    sort_by: str = "hits",
) -> dict[str, Any]:
    """Find query hits across topic articles and build excerpt contexts."""
    q = query.strip()
    if not q:
        return {"results": [], "article_count": 0, "portal_count": 0, "total_hits": 0}
    results: list[dict[str, Any]] = []
    portals: set[str] = set()
    total_hits = 0
    for article in articles:
        title = " ".join(str(article.get("title") or "").split())
        body = " ".join(str(article.get("body") or "").split())
        searchable = f"{title}\n\n{body}".strip()
        hits = len(_matches(searchable, q, whole_word))
        if hits == 0:
            continue
        excerpts = _make_excerpts(
            searchable,
            q,
            whole_word,
            max_excerpts=max_excerpts,
            context_chars=context_chars,
        )
        if max_excerpts <= 0:
            excerpts = []
        url = str(article.get("url") or "")
        for excerpt in excerpts:
            excerpt["url"] = text_fragment_url(
                url, excerpt["text"].strip("…").strip()
            )
        portal = str(article.get("portal") or article.get("source_name") or "unknown")
        portals.add(portal)
        total_hits += hits
        item = dict(article)
        item.update({"portal": portal, "hits": hits, "excerpts": excerpts})
        results.append(item)

    if sort_by == "recent":
        results.sort(
            key=lambda item: (
                str(item.get("published_at") or ""),
                item.get("hits", 0),
            ),
            reverse=True,
        )
    else:
        results.sort(
            key=lambda item: (
                -int(item.get("hits") or 0),
                str(item.get("published_at") or ""),
            ),
        )
    return {
        "results": results,
        "article_count": len(results),
        "portal_count": len(portals),
        "total_hits": total_hits,
    }
