from dataclasses import dataclass
import logging
import re
from urllib.parse import quote_plus

import feedparser
import httpx

logger = logging.getLogger(__name__)


@dataclass
class NewsArticle:
    keyword: str
    title: str
    source: str
    link: str
    published: str


def _clean_google_news_title(raw_title: str) -> tuple[str, str]:
    """Splits 'Headline - Source' returned by Google News RSS."""
    cleaned = re.sub(r"\s+", " ", raw_title).strip()
    if " - " in cleaned:
        parts = cleaned.rsplit(" - ", 1)
        return parts[0].strip(), parts[1].strip()
    return cleaned, ""


async def fetch_keyword_news(
    keywords: list[str],
    max_per_keyword: int = 3,
) -> dict[str, list[NewsArticle]]:
    """Fetches Korean news from Google News RSS for each configured keyword."""
    clean_keywords = [k.strip() for k in keywords if k and k.strip()]
    if not clean_keywords:
        return {}

    results: dict[str, list[NewsArticle]] = {}
    seen_titles: set[str] = set()

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; SynologyMorningBriefing/1.0)"
    }

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=headers) as client:
        for kw in clean_keywords:
            articles: list[NewsArticle] = []
            # when:2d biases toward fresh news from the last 48 hours
            q = quote_plus(f"{kw} when:2d")
            rss_url = f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
            try:
                resp = await client.get(rss_url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)

                for entry in parsed.entries:
                    if len(articles) >= max_per_keyword:
                        break
                    raw_title = str(entry.get("title") or "").strip()
                    link = str(entry.get("link") or "").strip()
                    if not raw_title or not link:
                        continue
                    title, source = _clean_google_news_title(raw_title)
                    norm_key = re.sub(r"[^0-9a-zA-Z가-힣]", "", title.lower())[:36]
                    if norm_key in seen_titles:
                        continue
                    seen_titles.add(norm_key)
                    if not source and entry.get("source"):
                        source = str(entry["source"].get("title") or "").strip()
                    published = str(entry.get("published") or "").strip()
                    articles.append(
                        NewsArticle(
                            keyword=kw,
                            title=title,
                            source=source,
                            link=link,
                            published=published,
                        )
                    )
            except Exception as exc:
                logger.warning("News RSS fetch failed for '%s': %s", kw, exc)

            results[kw] = articles

    return results
