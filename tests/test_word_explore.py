"""Unit tests for pure Word Explorer helpers."""

from __future__ import annotations

from dashboard.word_explore import (
    highlight_html,
    search_topic_articles,
    text_fragment_url,
    top_words,
)


def _articles() -> list[dict]:
    return [
        {
            "id": 1,
            "title": "Efisiensi energi nasional",
            "body": "Pemerintah mendorong efisiensi energi dan efisiensi anggaran.",
            "url": "https://portal.test/a",
            "portal": "portal-a",
            "published_at": "2026-12-10 09:00",
        },
        {
            "id": 2,
            "title": "Subsidi dan efisiensi",
            "body": "Efisiensi menjadi bahan diskusi <script>aman</script>.",
            "url": "https://portal.test/b",
            "portal": "portal-b",
            "published_at": "2026-12-12 09:00",
        },
        {
            "id": 3,
            "title": "Cuaca hari ini",
            "body": "Langit cerah tanpa kata kunci.",
            "url": "https://portal.test/c",
            "portal": "portal-a",
            "published_at": "2026-12-11 09:00",
        },
    ]


def test_top_words_counts_documents_and_filters_threshold() -> None:
    words = top_words(_articles(), min_articles=2, min_word_len=4, limit=10)
    assert words[0]["word"] == "efisiensi"
    assert words[0]["articles"] == 2
    assert all(item["articles"] >= 2 for item in words)
    assert all(len(item["word"]) >= 4 for item in words)
    limited = top_words(_articles(), min_articles=1, min_word_len=4, limit=2)
    assert len(limited) == 2


def test_highlight_html_escapes_and_marks() -> None:
    marked = highlight_html("Efisiensi <b>energi</b> dan efisiensi", "efisiensi")
    assert "<script>" not in marked
    assert marked.count("<mark class='cr-hl'>") == 2
    assert "Efisiensi" in marked and "efisiensi" in marked
    escaped = highlight_html("a < b & c", "b")
    assert "a &lt; <mark class='cr-hl'>b</mark> &amp; c" == escaped


def test_search_topic_articles_hits_excerpts_and_fragment_url() -> None:
    outcome = search_topic_articles(
        _articles(),
        "efisiensi",
        max_excerpts=1,
        context_chars=20,
        sort_by="hits",
    )
    assert outcome["article_count"] == 2
    assert outcome["portal_count"] == 2
    assert outcome["total_hits"] == 5
    first = outcome["results"][0]
    assert first["id"] == 1
    assert first["hits"] == 3
    assert len(first["excerpts"]) == 1
    assert "#:~:text=" in first["excerpts"][0]["url"]
    assert "efisiensi" in first["excerpts"][0]["text"].lower()

    recent = search_topic_articles(_articles(), "efisiensi", sort_by="recent")
    assert recent["results"][0]["id"] == 2

    whole = search_topic_articles(_articles(), "efisiensi", whole_word=True)
    assert whole["article_count"] == 2

    none = search_topic_articles(_articles(), "")
    assert none["article_count"] == 0


def test_text_fragment_url_encodes_excerpt() -> None:
    url = text_fragment_url("https://portal.test/a#top", "efisiensi energi")
    assert url == "https://portal.test/a#:~:text=efisiensi%20energi"
