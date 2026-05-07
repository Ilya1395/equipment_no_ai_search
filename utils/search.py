import re
import time
from dataclasses import dataclass
from typing import List, Optional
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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

SEARCH_ENGINES = {
    "Google.com": "google",
    "Ya.ru": "yandex",
    "Yahoo.com": "yahoo",
}

BLOCKED_DOMAINS = {
    "google.com", "www.google.com", "accounts.google.com", "support.google.com",
    "gstatic.com", "googleusercontent.com", "webcache.googleusercontent.com",
    "ya.ru", "yandex.ru", "www.yandex.ru", "passport.yandex.ru", "captcha.yandex.ru",
    "yastatic.net",
    "yahoo.com", "search.yahoo.com", "www.yahoo.com", "login.yahoo.com", "help.yahoo.com",
}

BAD_URL_PARTS = [
    "/search?", "captcha", "passport", "accounts.google", "consent.google",
    "javascript:", "mailto:", "tel:", "webcache", "translate.google",
]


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
    if not url or not url.startswith(("http://", "https://")):
        return False
    low = url.lower()
    if any(part in low for part in BAD_URL_PARTS):
        return False
    domain = get_domain(url)
    if not domain or domain in BLOCKED_DOMAINS:
        return False
    if any(domain.endswith("." + blocked) for blocked in BLOCKED_DOMAINS):
        return False
    return True


def unwrap_search_url(href: str, base_url: str = "") -> Optional[str]:
    if not href:
        return None
    href = href.strip()
    href = href.replace("&amp;", "&")
    if href.startswith("//"):
        href = "https:" + href
    if href.startswith("/") and base_url:
        href = urljoin(base_url, href)

    href = unquote(href)
    parsed = urlparse(href)
    qs = parse_qs(parsed.query)

    # Google: /url?q=..., Yahoo: RU=..., Yandex: url=..., redir url params.
    for key in ("q", "url", "u", "to", "target", "r", "RU", "rut", "uddg"):
        if key in qs and qs[key]:
            candidate = unquote(qs[key][0])
            if candidate.startswith(("http://", "https://")):
                return candidate

    if href.startswith(("http://", "https://")):
        return href
    return None


def search_urls_for_engine(engine: str, query: str) -> List[str]:
    q = quote_plus(query)
    if engine == "Google.com":
        return [
            f"https://www.google.com/search?q={q}&num=50&hl=ru&filter=0",
            f"https://www.google.com/search?q=%22{q}%22&num=50&hl=ru&filter=0",
        ]
    if engine == "Yahoo.com":
        return [
            f"https://search.yahoo.com/search?p={q}&n=50",
            f"https://search.yahoo.com/search?p=%22{q}%22&n=50",
        ]
    return [
        f"https://ya.ru/search/?text={q}&numdoc=50",
        f"https://yandex.ru/search/?text={q}&numdoc=50",
        f"https://yandex.ru/search/touch/?text={q}&numdoc=50",
        f"https://ya.ru/search/?text=%22{q}%22&numdoc=50",
    ]


def make_queries(class_name: str, subclass_name: str, model_code: str) -> List[str]:
    base = f"{class_name} {subclass_name} {model_code}"
    return [
        base,
        f"{base} характеристики",
        f"{model_code} характеристики",
        f"{model_code} технические характеристики",
        f"{model_code} паспорт",
    ]


def extract_search_results_from_html(html: str, base_url: str, max_results: int) -> List[SearchResult]:
    soup = BeautifulSoup(html, "html.parser")
    results: List[SearchResult] = []
    seen_domains = set()
    seen_urls = set()

    # 1. Нормальная обработка всех ссылок.
    for a in soup.find_all("a", href=True):
        url = unwrap_search_url(a.get("href", ""), base_url)
        if not url or not is_probably_external(url):
            continue
        domain = get_domain(url)
        if url in seen_urls or domain in seen_domains:
            continue
        title = clean_text(a.get_text(" ")) or domain
        parent = a.find_parent(["li", "div", "article", "section"]) or a.parent
        snippet = clean_text(parent.get_text(" ") if parent else "")[:700]
        results.append(SearchResult(title=title[:180], url=url, snippet=snippet))
        seen_urls.add(url)
        seen_domains.add(domain)
        if len(results) >= max_results:
            return results

    # 2. Резерв: вытаскиваем URL из всего HTML, если поисковик спрятал их не в href.
    for raw in re.findall(r"https?://[^\s'\"<>\\]+", html):
        url = unquote(raw).replace("&amp;", "&")
        url = re.split(r"[)\]}]", url)[0]
        if not is_probably_external(url):
            continue
        domain = get_domain(url)
        if url in seen_urls or domain in seen_domains:
            continue
        results.append(SearchResult(title=domain, url=url, snippet=""))
        seen_urls.add(url)
        seen_domains.add(domain)
        if len(results) >= max_results:
            break

    return results


def search_web(engine: str, class_name: str, subclass_name: str, model_code: str, max_results: int = 10) -> List[SearchResult]:
    results: List[SearchResult] = []
    seen_domains = set()
    seen_urls = set()

    for query in make_queries(class_name, subclass_name, model_code):
        for search_url in search_urls_for_engine(engine, query):
            try:
                response = requests.get(search_url, headers=HEADERS, timeout=25)
                response.raise_for_status()
            except Exception:
                continue

            page_results = extract_search_results_from_html(response.text, search_url, max_results=max_results)
            for item in page_results:
                domain = get_domain(item.url)
                if item.url in seen_urls or domain in seen_domains:
                    continue
                results.append(item)
                seen_urls.add(item.url)
                seen_domains.add(domain)
                if len(results) >= max_results:
                    return results
            time.sleep(REQUEST_DELAY_SECONDS)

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


def parse_manual_urls(raw_urls: str) -> List[SearchResult]:
    results: List[SearchResult] = []
    for line in (raw_urls or "").splitlines():
        url = line.strip()
        if not url:
            continue
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        if is_probably_external(url):
            domain = get_domain(url)
            results.append(SearchResult(title=domain, url=url, snippet="добавлено пользователем"))
    return results


def collect_sources(
    engine: str,
    class_name: str,
    subclass_name: str,
    model_code: str,
    max_results: int = 10,
    manual_urls: str = "",
) -> List[SourceDocument]:
    results = parse_manual_urls(manual_urls)
    remaining = max(max_results - len(results), 0)
    if remaining > 0:
        results.extend(search_web(engine, class_name, subclass_name, model_code, max_results=remaining))

    sources: List[SourceDocument] = []
    seen_urls = set()
    for result in results[:max_results]:
        if result.url in seen_urls:
            continue
        seen_urls.add(result.url)
        time.sleep(REQUEST_DELAY_SECONDS)
        domain = get_domain(result.url)
        text = ""
        status = "страница открыта"
        try:
            text = fetch_page_text(result.url)
            if not text:
                status = "страница открыта, но текст недоступен; использован заголовок и сниппет"
        except Exception as exc:
            status = f"страница недоступна, использован заголовок и сниппет: {type(exc).__name__}"

        combined_text = clean_text(" ".join([result.title, result.snippet, text]))
        if not combined_text:
            combined_text = clean_text(" ".join([domain, result.url]))

        sources.append(
            SourceDocument(
                title=result.title or domain,
                url=result.url,
                domain=domain,
                snippet=result.snippet,
                text=combined_text,
                status=status,
                model_code_found=model_code_in_text(model_code, combined_text),
            )
        )
    return sources
