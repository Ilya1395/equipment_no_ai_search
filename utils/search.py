import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

REQUEST_DELAY_SECONDS = 2

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}

SEARCH_ENGINES = {
    "Google.com": "google",
    "Ya.ru": "yandex",
    "Yahoo.com": "yahoo",
}

BLOCKED_DOMAINS = {
    "google.com", "www.google.com", "accounts.google.com", "support.google.com",
    "ya.ru", "yandex.ru", "www.yandex.ru", "passport.yandex.ru",
    "yahoo.com", "search.yahoo.com", "www.yahoo.com",
    "webcache.googleusercontent.com",
}


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""


@dataclass
class SourceDocument:
    title: str
    url: str
    domain: str
    snippet: str
    text: str
    status: str
    model_code_found: bool


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def get_domain(url: str) -> str:
    try:
        netloc = urlparse(url).netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def is_probably_external(url: str) -> bool:
    if not url.startswith(("http://", "https://")):
        return False
    domain = get_domain(url)
    if not domain or domain in BLOCKED_DOMAINS:
        return False
    if any(domain.endswith("." + blocked) for blocked in BLOCKED_DOMAINS):
        return False
    if any(bad in url.lower() for bad in ["/search?", "captcha", "passport", "accounts.google"]):
        return False
    return True


def unwrap_search_url(href: str, base_url: str = "") -> Optional[str]:
    if not href:
        return None
    href = href.strip()
    if href.startswith("//"):
        href = "https:" + href
    if href.startswith("/") and base_url:
        href = urljoin(base_url, href)

    parsed = urlparse(href)
    qs = parse_qs(parsed.query)

    for key in ("q", "url", "u", "to", "target", "r", "RU"):
        if key in qs and qs[key]:
            candidate = unquote(qs[key][0])
            if candidate.startswith(("http://", "https://")):
                return candidate

    if href.startswith(("http://", "https://")):
        return href
    return None


def build_search_url(engine: str, query: str) -> str:
    q = quote_plus(query)
    if engine == "Google.com":
        return f"https://www.google.com/search?q={q}&num=50&hl=ru"
    if engine == "Yahoo.com":
        return f"https://search.yahoo.com/search?p={q}&n=50"
    return f"https://ya.ru/search/?text={q}&numdoc=50"


def search_web(engine: str, query: str, max_results: int = 10) -> List[SearchResult]:
    search_url = build_search_url(engine, query)
    response = requests.get(search_url, headers=HEADERS, timeout=25)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    results: List[SearchResult] = []
    seen = set()

    for a in soup.find_all("a", href=True):
        url = unwrap_search_url(a.get("href", ""), search_url)
        if not url or not is_probably_external(url):
            continue
        domain = get_domain(url)
        if url in seen or domain in seen:
            continue
        title = clean_text(a.get_text(" ")) or domain
        if len(title) < 3:
            title = domain
        parent_text = clean_text(a.parent.get_text(" ") if a.parent else "")
        snippet = parent_text[:500]
        results.append(SearchResult(title=title[:180], url=url, snippet=snippet))
        seen.add(url)
        seen.add(domain)
        if len(results) >= max_results:
            break

    return results


def fetch_page_text(url: str, max_chars: int = 90000) -> str:
    response = requests.get(url, headers=HEADERS, timeout=25, allow_redirects=True)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").lower()
    if "pdf" in content_type or url.lower().endswith(".pdf"):
        return ""
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "svg", "form"]):
        tag.extract()
    title = clean_text(soup.title.get_text(" ")) if soup.title else ""
    body = clean_text(soup.get_text(" "))
    return clean_text((title + " " + body)[:max_chars])


def model_code_in_text(code: str, text: str) -> bool:
    def norm(s: str) -> str:
        return re.sub(r"[^0-9a-zа-яё]+", "", (s or "").lower())
    code_n = norm(code)
    text_n = norm(text)
    return bool(code_n and code_n in text_n)


def collect_sources(engine: str, class_name: str, subclass_name: str, model_code: str, max_results: int = 10) -> List[SourceDocument]:
    # По заданию: искать сочетание класс + подкласс + код модели.
    query = f"{class_name} {subclass_name} {model_code}"
    results = search_web(engine, query, max_results=max_results)

    sources: List[SourceDocument] = []
    for result in results:
        time.sleep(REQUEST_DELAY_SECONDS)
        domain = get_domain(result.url)
        text = ""
        status = "страница открыта"
        try:
            text = fetch_page_text(result.url)
        except Exception as exc:
            status = f"страница недоступна, использован сниппет выдачи: {type(exc).__name__}"

        combined_text = clean_text(" ".join([result.title, result.snippet, text]))
        found = model_code_in_text(model_code, combined_text)
        if not combined_text:
            continue

        sources.append(
            SourceDocument(
                title=result.title or domain,
                url=result.url,
                domain=domain,
                snippet=result.snippet,
                text=combined_text,
                status=status,
                model_code_found=found,
            )
        )
    return sources
