#!/usr/bin/env python3
"""
Fetch top UK, Global, and Hong Kong news stories from verified RSS feeds,
deduplicate across sections, clean text for Microsoft Edge Read Aloud,
and generate a warm broadsheet static webpage (pure Python stdlib).
"""

from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "feeds.json"
TEMPLATE_PATH = ROOT / "templates" / "briefing.html"
CSS_PATH = ROOT / "templates" / "styles.css"
JS_PATH = ROOT / "templates" / "reader.js"
OUTPUT_DIR = ROOT / "site"
OUTPUT_HTML = OUTPUT_DIR / "index.html"
OUTPUT_JSON = OUTPUT_DIR / "briefing.json"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

ORDINAL_WORDS = [
    "one", "two", "three", "four", "five",
    "six", "seven", "eight", "nine", "ten",
]

ORDINAL_WORDS_YUE = [
    "一", "二", "三", "四", "五",
    "六", "七", "八", "九", "十",
]

WEEKDAYS_YUE = {
    0: "星期一",
    1: "星期二",
    2: "星期三",
    3: "星期四",
    4: "星期五",
    5: "星期六",
    6: "星期日",
}

OUTLET_NAMES_YUE = {
    "The Guardian": "衛報",
    "BBC News": "BBC新聞",
    "Sky News": "天空新聞",
    "Al Jazeera": "半島電視台",
    "RTHK News": "香港電台",
    "South China Morning Post": "南華早報",
    "Hong Kong Free Press": "香港自由新聞",
}

SECTION_COPY_YUE = {
    "uk": {
        "short_label": "英國",
        "heading": "英國新聞",
        "spoken_intro": "首先，為你報道五則英國重點新聞。",
    },
    "global": {
        "short_label": "全球",
        "heading": "全球新聞",
        "spoken_intro": "跟住係國際新聞，以下係五則全球重點消息。",
    },
    "hong-kong": {
        "short_label": "香港",
        "heading": "香港新聞",
        "spoken_intro": "最後，為你報道五則香港本地新聞。",
    },
}

HK_CANTONESE_FIXES = [
    ("川普", "特朗普"),
    ("歐巴馬", "奧巴馬"),
    ("拜登", "拜登"),
    ("紐西蘭", "新西蘭"),
    ("雪梨", "悉尼"),
    ("義大利", "意大利"),
    ("沙烏地阿拉伯", "沙特阿拉伯"),
    ("報導", "報道"),
    ("軟體", "軟件"),
    ("網路", "網絡"),
    ("計程車", "的士"),
    ("公車", "巴士"),
    ("週一", "星期一"),
    ("週二", "星期二"),
    ("週三", "星期三"),
    ("週四", "星期四"),
    ("週五", "星期五"),
    ("週六", "星期六"),
    ("週日", "星期日"),
    ("週天", "星期日"),
    ("周一", "星期一"),
    ("周二", "星期二"),
    ("周三", "星期三"),
    ("周四", "星期四"),
    ("周五", "星期五"),
    ("周六", "星期六"),
    ("周日", "星期日"),
    ("第 10 號", "唐寧街十號"),
    ("第10號", "唐寧街十號"),
    ("。", "。"),
]

SKIP_URL_PATTERNS = re.compile(
    r"(/video/|/videos/|/podcasts?/|/live/|/gallery/|/pictures/|"
    r"/in-pictures|/audio/|/crossword|/quizzes?/|/newsletters?/|"
    r"/sport/live/|/liveblog|live-updates)",
    re.IGNORECASE,
)

SKIP_TITLE_PATTERNS = re.compile(
    r"^(watch\s*:|listen\s*:|live\s*:|live\s+updates?\s*:|podcast\s*:|"
    r"morning\s+briefing\s*:|in\s+pictures\s*:|photos?\s*:|quiz\s*:|"
    r"daily\s+quiz|crossword|sudoku|weather\s+outlook|horoscope)",
    re.IGNORECASE,
)

SKIP_TITLE_CONTAINS = re.compile(
    r"(in pictures|photo essay|as it happened|live updates|live blog|"
    r"watch live|listen again|corrections and clarifications|"
    r"subscribe to|sign up to our|things to watch in \d{4}|"
    r"morning mail|afternoon update|friday briefing|monday briefing|"
    r"tuesday briefing|wednesday briefing|thursday briefing)",
    re.IGNORECASE,
)

BOILERPLATE_PATTERNS = [
    re.compile(r"\bcontinue reading\.{0,3}\s*$", re.IGNORECASE),
    re.compile(r"\bread more\.{0,3}\s*$", re.IGNORECASE),
    re.compile(r"\bfull story\.{0,3}\s*$", re.IGNORECASE),
    re.compile(r"\bmore on this story.*$", re.IGNORECASE),
    re.compile(r"\bclick here.*$", re.IGNORECASE),
    re.compile(r"\bsign up for.*?newsletter.*$", re.IGNORECASE),
    re.compile(r"\bget the latest news.*$", re.IGNORECASE),
    re.compile(r"\bsubscribe to continue.*$", re.IGNORECASE),
    re.compile(r"\bthis article appeared in the print edition.*$", re.IGNORECASE),
    re.compile(r"\(reporting by [^)]*\)", re.IGNORECASE),
    re.compile(r"\(editing by [^)]*\)", re.IGNORECASE),
    re.compile(r"^[A-Z][A-Z\s,.-]{2,30}\s*\([^)]{2,25}\)\s*[—–-]\s*"),
    re.compile(r"^Image source,[^.]*?(?=Yellow|The|A |An |In |More |New |Police|Two|Three|Four|Five|Dozens|Hundreds|Thousands|President|Prime|UK|US|China|Hong Kong)", re.IGNORECASE),
    re.compile(r"Image source,\s*[^.\n]+", re.IGNORECASE),
    re.compile(r"Image caption,\s*[^.\n]+", re.IGNORECASE),
    re.compile(r"Photograph:\s*[^.\n]+", re.IGNORECASE),
    re.compile(r"File photo:[^.\n]+", re.IGNORECASE),
    re.compile(r"Photo:\s*[^.\n]+", re.IGNORECASE),
    re.compile(r"\s*\|?\s*The Guardian\s*$", re.IGNORECASE),
    re.compile(r"\s*-\s*BBC News\s*$", re.IGNORECASE),
    re.compile(r"\s*-\s*RTHK\s*$", re.IGNORECASE),
    re.compile(r"\s*\|\s*Al Jazeera\s*$", re.IGNORECASE),
    re.compile(r"\s*-\s*South China Morning Post\s*$", re.IGNORECASE),
    re.compile(r"\s*-\s*Hong Kong Free Press.*$", re.IGNORECASE),
]

PARA_REJECT = re.compile(
    r"(cookie|sign up|newsletter|copyright|all rights reserved|subscribe|"
    r"javascript|follow us|download the|bbc\.co\.uk|read more:|share this|"
    r"image source,|image caption,|media caption,|photograph:|getty images|"
    r"reuters/|afp/|ap photo|additional reporting|support our journalism|"
    r"donate today|keep reading|advertisement|this content is not available|"
    r"whatsapp-stroke|copylink|add al jazeera|published on \d+|"
    r"published\s+\d+\s+(hours?|minutes?|days?)\s+ago)",
    re.IGNORECASE,
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "from", "into", "over", "after",
    "amid", "under", "about", "more", "says", "said", "have", "has", "had",
    "will", "would", "could", "been", "being", "their", "they", "this",
    "than", "then", "when", "what", "where", "which", "while", "who",
    "year", "years", "today", "news", "first", "part", "parts", "new",
    "people", "world", "city", "hong", "kong", "uk", "us", "britain",
    "british", "britons", "china", "chinese", "report", "reports", "day",
    "days", "force", "comes", "starts", "into", "makes", "making", "law",
    "ever", "buying", "sell", "sale", "born", "million", "millions",
}

SYNONYMS = {
    "smoking": "tobacco",
    "smoke": "tobacco",
    "cigarette": "tobacco",
    "cigarettes": "tobacco",
    "banning": "ban",
    "banned": "ban",
    "bans": "ban",
    "lifelong": "generation",
    "under": "young",
    "jan": "january",
    "feb": "february",
    "mar": "march",
    "apr": "april",
    "jun": "june",
    "jul": "july",
    "aug": "august",
    "sep": "september",
    "sept": "september",
    "oct": "october",
    "nov": "november",
    "dec": "december",
    "warnings": "warning",
    "storms": "storm",
    "strikes": "strike",
    "attacks": "attack",
    "delays": "delay",
    "delayed": "delay",
    "protests": "protest",
    "prices": "price",
    "bills": "bill",
    "fares": "fare",
    "tariffs": "tariff",
    "flights": "flight",
    "travellers": "travel",
    "travelers": "travel",
}

UNIT_WORDS = {
    "bn": "billion",
    "b": "billion",
    "m": "million",
    "mn": "million",
    "k": "thousand",
}


def fetch_bytes(url: str, timeout: int = 12) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, text/xml, text/html, */*",
            "Accept-Language": "en-GB,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def clean_url(url: str) -> str:
    url = url.strip()
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    drop_params = {
        "at_medium", "at_campaign", "utm_source", "utm_medium",
        "utm_campaign", "utm_term", "utm_content", "traffic_source",
        "ocid", "CMP", "cmp", "fbclid", "gclid",
    }
    query_pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if k not in drop_params
    ]
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query_pairs), "")
    )


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    # Drop scripts/styles/figures/captions completely before stripping tags
    text = re.sub(r"<(script|style|figcaption|aside|nav|footer)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    # Turn block closing boundaries into clean sentence breaks
    text = re.sub(r"</(p|div|li|h[1-6])>", ". ", text, flags=re.I)
    text = re.sub(r"<(br|p|div|li|h[1-6])[^>]*>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = html.unescape(text)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff\xa0]+", " ", text)
    text = re.sub(r"([.!?])\s*\.", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_for_speech(text: str) -> str:
    """Normalize punctuation, symbols, and abbreviations for smooth Edge Read Aloud cadence."""
    if not text:
        return ""

    t = text.strip()
    # Replace smart punctuation with consistent readable forms
    t = (
        t.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", ", ")
        .replace("\u2014", ", ")
        .replace("\u2026", "...")
    )

    # Remove raw URLs and bare emails (keep ellipsis markers until trim_to_bulletin drops truncated sentences)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", "", t)
    t = re.sub(r"\[\s*\.\.\.\s*\]\.?", "...", t)

    # Strip Al Jazeera-style social bar if leaked before article text
    t = re.sub(
        r"^.*?\bPublished On\s+\d{1,2}\s+[A-Za-z]+\s+\d{4}(?:\s+\d{1,2}\s+[A-Za-z]+\s+\d{4})?\s*",
        "",
        t,
        flags=re.IGNORECASE,
    )

    # Strip common boilerplate snippets
    for pat in BOILERPLATE_PATTERNS:
        t = pat.sub("", t).strip()

    # Currency expansions (HK$, US$, £, $, €) — only consume whitespace before a real unit!
    def expand_currency(match: re.Match[str], singular: str, plural: str) -> str:
        num = match.group(1)
        unit_key = (match.group(2) or "").lower()
        unit = UNIT_WORDS.get(unit_key, "")
        label = singular if num == "1" and not unit else plural
        if unit:
            return f"{num} {unit} {label}"
        return f"{num} {label}"

    t = re.sub(
        r"HK\$\s*(\d+(?:[.,]\d+)?)(?:\s*(bn|mn|b|m|k)\b)?",
        lambda m: expand_currency(m, "Hong Kong dollar", "Hong Kong dollars"),
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"US\$\s*(\d+(?:[.,]\d+)?)(?:\s*(bn|mn|b|m|k)\b)?",
        lambda m: expand_currency(m, "US dollar", "US dollars"),
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"£\s*(\d+(?:[.,]\d+)?)(?:\s*(bn|mn|b|m|k)\b)?",
        lambda m: expand_currency(m, "pound", "pounds"),
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"\$\s*(\d+(?:[.,]\d+)?)(?:\s*(bn|mn|b|m|k)\b)?",
        lambda m: expand_currency(m, "dollar", "dollars"),
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"€\s*(\d+(?:[.,]\d+)?)(?:\s*(bn|mn|b|m|k)\b)?",
        lambda m: expand_currency(m, "euro", "euros"),
        t,
        flags=re.IGNORECASE,
    )

    # Shorthand abbreviations that often read awkwardly aloud
    replacements = [
        (r"\bgovt\.?\b", "government"),
        (r"\bmins\.?\b", "minutes"),
        (r"\bhrs\.?\b", "hours"),
        (r"\byrs\.?\b", "years"),
        (r"\bapprox\.?\b", "approximately"),
        (r"\bdept\.?\b", "department"),
        (r"\bNo\.\s*(\d+)", r"Number \1"),
        (r"\s&\s", " and "),
        (r"\bw/\b", "with"),
        (r"\b(\d+)\s*°C\b", r"\1 degrees Celsius"),
        (r"\b(\d+)\s*°F\b", r"\1 degrees Fahrenheit"),
        (r"\b(\d+)\s*mph\b", r"\1 miles per hour"),
        (r"\b(\d+)\s*km/h\b", r"\1 kilometres per hour"),
        (r"\b(\d+(?:\.\d+)?)%", r"\1 percent"),
        (r"\b(\d+(?:\.\d+)?)\s*am\b", r"\1 a.m."),
        (r"\b(\d+(?:\.\d+)?)\s*pm\b", r"\1 p.m."),
        (r"\bHKSAR\b", "Hong Kong Special Administrative Region"),
        (r"\bLegCo\b", "Legislative Council"),
        (r"\bHKMA\b", "Hong Kong Monetary Authority"),
        (r"\bNHS\b", "N H S"),
    ]
    for pat, repl in replacements:
        t = re.sub(pat, repl, t)

    # Tidy duplicate punctuation and missing spaces after sentence stops
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r",\s*,+", ", ", t)
    t = re.sub(r"\.\s*,+", ". ", t)
    t = re.sub(r"([.!?])\s*\.(?!\.)", r"\1", t)
    t = re.sub(r"([a-z0-9])\.([A-Z])", r"\1. \2", t)
    t = re.sub(r'([.!?])"([A-Z])', r'\1 "\2', t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = t.strip(" ,;-–—")
    return t


def ensure_sentence_end(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    if text[-1] in ".!?":
        return text
    if text.endswith(('"', "'")) and len(text) >= 2 and text[-2] in ".!?":
        return text
    return text + "."


def split_sentences(text: str) -> list[str]:
    # Split on sentence punctuation while protecting common abbreviations
    protected = text
    for abbrev in ("Mr.", "Mrs.", "Ms.", "Dr.", "Prof.", "St.", "Gen.", "Rep.", "Sen.", "U.S.", "U.K.", "E.U.", "a.m.", "p.m.", "e.g.", "i.e.", "vs."):
        protected = protected.replace(abbrev, abbrev.replace(".", "<DOT>"))
    protected = re.sub(r"\b([A-Z])\.", r"\1<DOT>", protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", protected)
    out = [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]
    return out


def trim_to_bulletin(text: str, min_words: int = 55, max_words: int = 95) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return ensure_sentence_end(text)

    # Drop truncated RSS teaser fragments ending in ellipsis or dangling prepositions
    complete_sentences = [
        s for s in sentences
        if not s.endswith(("..", "..."))
        and ".." not in s[-6:]
        and not re.search(r"^\d+\.\s+[A-Z][^.!?]+$", s)
        and not re.search(r"\b(in|of|the|their|to|for|with|and|or|an|a|by|at|on|from|that|mean)\.$", s, re.I)
    ]
    if complete_sentences:
        sentences = complete_sentences

    chosen: list[str] = []
    word_count = 0
    for sent in sentences:
        # Skip meta/editorial trailing sentences or truncated mid-clause teasers
        if re.search(r"(follow our live|read the full|this is a developing story|more to follow|click here|reporting by|here are five things to watch)", sent, re.I):
            continue
        w = len(sent.split())
        if w < 4:
            continue
        if chosen and word_count + w > max_words:
            # Allow slight overage only if we're still below minimum
            if word_count < min_words and word_count + w <= max_words + 20:
                chosen.append(sent)
                word_count += w
            break
        chosen.append(sent)
        word_count += w
        if word_count >= max_words:
            break

    if not chosen:
        words = [w for w in text.replace("...", "").split()][:max_words]
        return ensure_sentence_end(" ".join(words))

    result = " ".join(chosen).strip()
    return ensure_sentence_end(result)


def remove_headline_echo(headline: str, body: str) -> str:
    """Guardian RSS sometimes repeats a standfirst that closely mirrors the title."""
    h_norm = re.sub(r"[^a-z0-9]+", " ", headline.lower()).strip()
    b_norm = re.sub(r"[^a-z0-9]+", " ", body.lower()).strip()
    if h_norm and b_norm.startswith(h_norm) and len(body) > len(headline) + 30:
        body = body[len(headline):].lstrip(" .:-–—")
    return body


def fingerprint(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]{3,}", text.lower())
    out = set()
    for t in tokens:
        t = SYNONYMS.get(t, t)
        if t not in STOPWORDS:
            out.add(t)
    return out


def title_bigrams(text: str) -> set[tuple[str, str]]:
    tokens = [
        SYNONYMS.get(t, t)
        for t in re.findall(r"[a-z0-9]{4,}", text.lower())
        if t not in STOPWORDS
    ]
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def is_duplicate(title: str, body: str, seen_entries: list[tuple[set[str], set[str], set[tuple[str, str]]]]) -> bool:
    t_fp = fingerprint(title)
    b_fp = fingerprint(f"{title} {' '.join(body.split()[:40])}")
    bg = title_bigrams(title)
    for prev_t, prev_b, prev_bg in seen_entries:
        if bg and prev_bg and (bg & prev_bg):
            return True
        if len(t_fp) >= 2 and len(prev_t) >= 2:
            t_overlap = len(t_fp & prev_t)
            t_smaller = min(len(t_fp), len(prev_t))
            if t_overlap >= 3 and t_overlap / t_smaller >= 0.45:
                return True
        if len(b_fp) >= 6 and len(prev_b) >= 6:
            b_overlap = len(b_fp & prev_b)
            b_smaller = min(len(b_fp), len(prev_b))
            if b_overlap >= 5 and b_overlap / b_smaller >= 0.35:
                return True
            if b_overlap >= 7:
                return True
    return False


def parse_pubdate(raw: str) -> dt.datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except Exception:
        pass
    try:
        iso = raw.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except Exception:
        return None


def fetch_article_excerpt(url: str, target_words: int = 85) -> str:
    if not url:
        return ""
    try:
        raw = fetch_bytes(url, timeout=9).decode("utf-8", errors="ignore")
    except Exception:
        return ""

    # Narrow to main article element when present
    m = re.search(r"<article[^>]*>(.*?)</article>", raw, re.S | re.I)
    scope = m.group(1) if m else raw
    paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", scope, re.S | re.I)

    collected: list[str] = []
    total_words = 0
    for p in paragraphs:
        text = strip_html(p)
        words = text.split()
        if len(words) < 12:
            continue
        if PARA_REJECT.search(text):
            continue
        if text.startswith(("By ", "Updated ", "Published ")):
            continue
        collected.append(text)
        total_words += len(words)
        if total_words >= target_words:
            break

    return " ".join(collected)


def parse_feed(feed_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    url = feed_cfg["url"]
    source_name = feed_cfg["name"]
    priority = int(feed_cfg.get("priority", 1))
    enrich = bool(feed_cfg.get("enrich_article", False))

    try:
        xml_bytes = fetch_bytes(url, timeout=12)
        root = ET.fromstring(xml_bytes)
    except Exception as exc:
        print(f"[warn] Failed to fetch/parse {source_name} ({url}): {exc}", file=sys.stderr)
        return []

    items = root.findall(".//item")
    if not items:
        # Atom fallback
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = root.findall(".//atom:entry", ns)

    parsed_items: list[dict[str, Any]] = []
    now_utc = dt.datetime.now(dt.timezone.utc)

    for rank, item in enumerate(items[:25]):
        title_raw = item.findtext("title") or item.findtext("{http://www.w3.org/2005/Atom}title") or ""
        link_raw = item.findtext("link") or ""
        if not link_raw:
            link_el = item.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link_raw = link_el.attrib.get("href", "")

        desc_raw = (
            item.findtext("description")
            or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
            or item.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        )
        pub_raw = (
            item.findtext("pubDate")
            or item.findtext("{http://www.w3.org/2005/Atom}updated")
            or item.findtext("{http://purl.org/dc/elements/1.1/}date")
            or ""
        )

        title = normalize_for_speech(strip_html(title_raw))
        link = clean_url(link_raw)
        if not title or len(title.split()) < 4:
            continue
        if SKIP_URL_PATTERNS.search(link):
            continue
        if SKIP_TITLE_PATTERNS.search(title) or SKIP_TITLE_CONTAINS.search(title):
            continue

        body_text = strip_html(desc_raw)
        body_text = remove_headline_echo(title, body_text)
        body_text = normalize_for_speech(body_text)

        # Ignore very old stories (> 48 hours) if a date is available
        pub_dt = parse_pubdate(pub_raw)
        if pub_dt and (now_utc - pub_dt).total_seconds() > 48 * 3600:
            continue

        parsed_items.append(
            {
                "title": ensure_sentence_end(title),
                "display_title": title.rstrip("."),
                "raw_body": body_text,
                "url": link,
                "source": source_name,
                "priority": priority,
                "rank": rank,
                "enrich": enrich,
                "published_at": pub_dt.isoformat() if pub_dt else "",
            }
        )

    return parsed_items


def select_section_stories(
    section_cfg: dict[str, Any],
    count: int,
    min_words: int,
    max_words: int,
    seen_entries: list[tuple[set[str], set[str]]],
    seen_urls: set[str],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for feed in section_cfg["feeds"]:
        candidates.extend(parse_feed(feed))

    # Interleave feeds cleanly: prioritize higher-rank stories across priority-1 sources
    candidates.sort(key=lambda x: (x["priority"], x["rank"]))

    selected: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}

    for pass_limit, require_rich in ((2, True), (3, True), (3, False), (5, False)):
        for item in candidates:
            if len(selected) >= count:
                break
            url = item["url"]
            if url and url in seen_urls:
                continue
            src = item["source"]
            if source_counts.get(src, 0) >= pass_limit:
                continue
            if is_duplicate(item["display_title"], item["raw_body"], seen_entries):
                continue

            body = item["raw_body"]
            if len(body.split()) < 38 and item["enrich"] and url:
                excerpt = fetch_article_excerpt(url, target_words=max_words)
                excerpt_clean = normalize_for_speech(excerpt)
                if len(excerpt_clean.split()) > len(body.split()) + 12:
                    body = excerpt_clean

            # Cache enriched text so later passes don't re-fetch
            item["raw_body"] = body

            # Reject ultra-thin paywalled stubs with almost no content
            wc = len(body.split())
            if wc < 20:
                continue
            if require_rich and wc < 38:
                continue

            if is_duplicate(item["display_title"], body, seen_entries):
                continue

            summary = trim_to_bulletin(body, min_words=min_words, max_words=max_words)
            if len(summary.split()) < 18:
                continue

            item_out = {
                "title": item["display_title"],
                "spoken_title": item["title"],
                "summary": summary,
                "source": src,
                "url": url,
                "published_at": item["published_at"],
                "word_count": len(summary.split()) + len(item["display_title"].split()),
            }
            selected.append(item_out)
            if url:
                seen_urls.add(url)
            seen_entries.append(
                (
                    fingerprint(item["display_title"]),
                    fingerprint(f"{item['display_title']} {' '.join(body.split()[:40])}"),
                    title_bigrams(item["display_title"]),
                )
            )
            source_counts[src] = source_counts.get(src, 0) + 1
        if len(selected) >= count:
            break

    return selected


def format_ordinal_date(d: dt.datetime) -> str:
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


def format_cantonese_date(d: dt.datetime) -> str:
    weekday = WEEKDAYS_YUE.get(d.weekday(), "")
    return f"{d.year}年{d.month}月{d.day}日，{weekday}"


def polish_cantonese(text: str, is_title: bool = False) -> str:
    if not text:
        return ""
    t = text.strip()
    for src, dst in HK_CANTONESE_FIXES:
        t = t.replace(src, dst)
    # Remove stray spaces around % and CJK punctuation for natural Cantonese TTS
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1%", t)
    t = re.sub(r"\s*([，。！？；：、])\s*", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[-1] not in "。！？.!?":
        t += "。"
    return t


def translate_batch_to_cantonese(texts: list[str]) -> list[str]:
    """Batch-translate English strings to natural Hong Kong Cantonese via clients5 multi-q."""
    if not texts:
        return []
    qs = "&".join("q=" + urllib.parse.quote(t) for t in texts)
    for target_lang in ("yue", "zh-HK"):
        try:
            url = f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl={target_lang}&{qs}"
            raw = fetch_bytes(url, timeout=15).decode("utf-8")
            data = json.loads(raw)
            if isinstance(data, list) and len(data) == len(texts):
                out = []
                for item in data:
                    if isinstance(item, list):
                        out.append(str(item[0] if item else ""))
                    else:
                        out.append(str(item))
                return out
        except Exception as exc:
            print(f"[warn] Batch Cantonese translation ({target_lang}) failed: {exc}", file=sys.stderr)
    return [""] * len(texts)


def fetch_zh_fallback_stories(sec_id: str, count: int) -> list[dict[str, str]]:
    """Fallback to official RTHK / BBC Traditional Chinese RSS feeds if translation is unavailable."""
    feeds_by_sec = {
        "hong-kong": [("香港電台", "https://rthk.hk/rthk/news/rss/c_expressnews_clocal.xml")],
        "global": [
            ("香港電台", "https://rthk.hk/rthk/news/rss/c_expressnews_cinternational.xml"),
            ("BBC新聞", "https://feeds.bbci.co.uk/zhongwen/trad/rss.xml"),
        ],
        "uk": [
            ("BBC新聞", "https://feeds.bbci.co.uk/zhongwen/trad/rss.xml"),
            ("香港電台", "https://rthk.hk/rthk/news/rss/c_expressnews_cinternational.xml"),
        ],
    }
    collected: list[dict[str, str]] = []
    for source_zh, url in feeds_by_sec.get(sec_id, []):
        try:
            root = ET.fromstring(fetch_bytes(url, timeout=12))
            for item in root.findall(".//item"):
                t = polish_cantonese(strip_html(item.findtext("title") or ""), is_title=True)
                d = polish_cantonese(strip_html(item.findtext("description") or ""), is_title=False)
                if len(t) < 6 or len(d) < 20:
                    continue
                # Trim cleanly to ~160-220 Chinese characters (~45s radio bulletin)
                sents = re.split(r"(?<=[。！？])", d)
                trimmed = ""
                for s in sents:
                    if not s.strip():
                        continue
                    if trimmed and len(trimmed) + len(s) > 200:
                        break
                    trimmed += s
                collected.append({"title_yue": t, "summary_yue": polish_cantonese(trimmed or d[:200]), "source_yue": source_zh})
                if len(collected) >= count:
                    return collected
        except Exception as exc:
            print(f"[warn] ZH fallback feed failed ({url}): {exc}", file=sys.stderr)
    return collected


def estimate_minutes(total_words: int, wpm: int = 155) -> int:
    return max(1, round(total_words / wpm))


def render_html(briefing: dict[str, Any]) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")
    js = JS_PATH.read_text(encoding="utf-8")

    nav_links = []
    section_blocks = []
    source_groups = []

    i18n_payload: dict[str, Any] = {
        "en": {
            "html_lang": "en-GB",
            "page_title": f"{briefing['title']} — {briefing['date_spoken']}",
            "nav_brand": "Morning Briefing",
            "nav_sources": "Sources",
            "edition_meta": f"{briefing['edition_label']} · {briefing['updated_time_label']}",
            "edge_tip": "Edge shortcut:",
            "masthead_title": f"Good morning. Here is your news briefing for {briefing['date_spoken']}.",
            "masthead_lead": (
                "Today's edition brings you the top five stories from the United Kingdom, "
                "the top five global stories, and the top five stories from Hong Kong. "
                f"Listening time is about {briefing['estimated_minutes']} minutes."
            ),
            "stat_stories": f"{briefing['total_stories']} stories",
            "stat_listen": f"About {briefing['estimated_minutes']} min listen",
            "stat_schedule": "Updated daily at 05:00 UK time",
            "sign_off": briefing["sign_off"],
            "sources_heading": "Sources & Original Articles",
            "sources_note": "All reporting links from today's edition are collected here so your listening session stays uninterrupted.",
            "footer": (
                "Compiled automatically at 05:00 Europe/London from public RSS feeds of "
                "The Guardian, BBC News, Sky News, Al Jazeera, RTHK News, "
                "South China Morning Post, and Hong Kong Free Press. "
                "All stories are credited to their original publishers."
            ),
            "btn_read": "Read aloud",
            "btn_pause": "Pause",
            "btn_resume": "Resume",
            "btn_listen": "Listen \u25b8",
            "btn_reading": "Reading\u2026",
            "btn_open_src": "Open original article \u2197",
            "status_ready": f"Ready · {briefing['total_stories']} stories",
            "status_reading": "Reading",
            "status_paused": "Paused",
            "status_done": "Finished reading briefing",
            "label_intro": "Opening",
            "label_closing": "Closing",
            "sections": {},
            "stories": {},
        },
        "yue": {
            "html_lang": "zh-HK",
            "page_title": f"早晨新聞簡報 — {briefing['date_yue']}",
            "nav_brand": "早晨新聞簡報",
            "nav_sources": "原文連結",
            "edition_meta": f"{briefing['edition_label_yue']} · {briefing['updated_time_yue']}",
            "edge_tip": "Edge 快捷鍵：",
            "masthead_title": f"早晨，以下係 {briefing['date_yue']} 嘅新聞簡報。",
            "masthead_lead": (
                f"今日為你報道英國、全球同香港各五則重點新聞，成節大約需要 {briefing['estimated_minutes']} 分鐘。"
            ),
            "stat_stories": f"共 {briefing['total_stories']} 則新聞",
            "stat_listen": f"大約 {briefing['estimated_minutes']} 分鐘",
            "stat_schedule": "每日英國時間 05:00 更新",
            "sign_off": briefing["sign_off_yue"],
            "sources_heading": "新聞來源及原文連結",
            "sources_note": "今日所有報道嘅原文連結都集中喺呢度，方便你專心收聽。",
            "footer": (
                "每日英國時間 05:00 自動整理自《衛報》、BBC新聞、天空新聞、半島電視台、"
                "香港電台、《南華早報》及《香港自由新聞》公開 RSS 來源；"
                "廣東話版本由自動翻譯生成並作本地用詞校對，所有內容版權歸原出版機構所有。"
            ),
            "btn_read": "朗讀新聞",
            "btn_pause": "暫停",
            "btn_resume": "繼續",
            "btn_listen": "收聽 \u25b8",
            "btn_reading": "朗讀緊\u2026",
            "btn_open_src": "閱讀原文 \u2197",
            "status_ready": f"準備好 · {briefing['total_stories']} 則新聞",
            "status_reading": "朗讀緊",
            "status_paused": "已暫停",
            "status_done": "新聞簡報已讀完",
            "label_intro": "開場",
            "label_closing": "結尾",
            "sections": {},
            "stories": {},
        },
    }

    for sec in briefing["sections"]:
        sec_id = sec["id"]
        nav_links.append(
            f'<a href="#{sec_id}" data-sec-nav="{sec_id}">{html.escape(sec["short_label"])}</a>'
        )
        i18n_payload["en"]["sections"][sec_id] = {
            "short_label": sec["short_label"],
            "heading": sec["heading"],
            "spoken_intro": sec["spoken_intro"],
        }
        i18n_payload["yue"]["sections"][sec_id] = {
            "short_label": sec["short_label_yue"],
            "heading": sec["heading_yue"],
            "spoken_intro": sec["spoken_intro_yue"],
        }

        articles = []
        source_items = []
        for idx, story in enumerate(sec["stories"], start=1):
            ordinal = ORDINAL_WORDS[idx - 1] if idx <= len(ORDINAL_WORDS) else str(idx)
            ordinal_yue = ORDINAL_WORDS_YUE[idx - 1] if idx <= len(ORDINAL_WORDS_YUE) else str(idx)
            num_label = f"{idx:02d}"
            story_dom_id = f"{sec_id}-story-{idx}"
            title_esc = html.escape(story["title"])
            spoken_title_esc = html.escape(story["spoken_title"])
            summary_esc = html.escape(story["summary"])
            source_esc = html.escape(story["source"])
            url_esc = html.escape(story["url"])

            i18n_payload["en"]["stories"][story_dom_id] = {
                "ordinal": f"Story {ordinal}. ",
                "headline": story["spoken_title"],
                "summary": story["summary"],
                "credit": f"Reported by {story['source']}.",
                "source_title": story["title"],
                "source_outlet": story["source"],
            }
            i18n_payload["yue"]["stories"][story_dom_id] = {
                "ordinal": f"第{ordinal_yue}則新聞。",
                "headline": story["title_yue"],
                "summary": story["summary_yue"],
                "credit": f"由{story['source_yue']}報道。",
                "source_title": story["title_yue"].rstrip("。"),
                "source_outlet": story["source_yue"],
            }

            subtle_link = ""
            if url_esc:
                subtle_link = (
                    f'<a class="story-ext" href="{url_esc}" target="_blank" '
                    f'rel="noopener noreferrer" tabindex="-1">'
                    f'Open original article &#8599;</a>'
                )
                source_items.append(
                    f'<li data-src-item="{story_dom_id}"><span class="src-num">{num_label}</span>'
                    f'<a href="{url_esc}" target="_blank" rel="noopener noreferrer">'
                    f'{title_esc}</a> '
                    f'<span class="src-outlet">&mdash; {source_esc}</span></li>'
                )

            articles.append(
                f"""<article class="story" id="{story_dom_id}">
  <h3 class="story-headline">
    <span class="story-marker" aria-hidden="true">{num_label}</span>
    <span class="sr-only story-ordinal">Story {ordinal}. </span><span class="story-title-text">{spoken_title_esc}</span>
  </h3>
  <p class="story-body"><span class="story-summary-text">{summary_esc}</span> <span class="story-credit">Reported by {source_esc}.</span></p>
  <div class="story-actions" aria-hidden="true">
    <button class="story-listen" type="button" data-story-id="{story_dom_id}">Listen &#9656;</button>
    {subtle_link}
  </div>
</article>"""
            )

        section_blocks.append(
            f"""<section class="briefing-section" id="{sec_id}" aria-labelledby="{sec_id}-heading">
  <div class="section-header">
    <span class="section-kicker" aria-hidden="true" data-sec-kicker="{sec_id}">{html.escape(sec['heading'])}</span>
    <h2 id="{sec_id}-heading" class="section-spoken-heading" data-sec-intro="{sec_id}">{html.escape(sec['spoken_intro'])}</h2>
  </div>
  <div class="story-list">
    {''.join(articles)}
  </div>
</section>"""
        )

        if source_items:
            source_groups.append(
                f"""<div class="source-group">
  <h3 data-src-group="{sec_id}">{html.escape(sec['heading'])}</h3>
  <ol>
    {''.join(source_items)}
  </ol>
</div>"""
            )

    safe_json = json.dumps(i18n_payload, ensure_ascii=False).replace("</", "<\\/")

    replacements = {
        "{{INLINE_CSS}}": css,
        "{{INLINE_JS}}": js,
        "{{I18N_JSON}}": safe_json,
        "{{PAGE_TITLE}}": html.escape(f"{briefing['title']} — {briefing['date_spoken']}"),
        "{{META_DESCRIPTION}}": html.escape(
            f"Daily morning news briefing for {briefing['date_spoken']}: top five UK, global, and Hong Kong stories in English and Cantonese."
        ),
        "{{EDITION_LABEL}}": html.escape(briefing["edition_label"]),
        "{{DATE_SPOKEN}}": html.escape(briefing["date_spoken"]),
        "{{UPDATED_TIME_LABEL}}": html.escape(briefing["updated_time_label"]),
        "{{TOTAL_STORIES}}": str(briefing["total_stories"]),
        "{{LISTEN_MINUTES}}": str(briefing["estimated_minutes"]),
        "{{NAV_LINKS}}": " ".join(nav_links),
        "{{SECTIONS_HTML}}": "\n".join(section_blocks),
        "{{SOURCES_HTML}}": "\n".join(source_groups),
        "{{SIGN_OFF}}": html.escape(briefing["sign_off"]),
    }

    output = template
    for key, val in replacements.items():
        output = output.replace(key, val)
    return output


def build() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    tz = ZoneInfo(cfg["timezone"])
    now_local = dt.datetime.now(tz)
    date_spoken = format_ordinal_date(now_local)
    date_yue = format_cantonese_date(now_local)

    seen_entries: list[tuple[set[str], set[str], set[tuple[str, str]]]] = []
    seen_urls: set[str] = set()
    sections_out = []
    total_words = 0
    total_stories = 0
    translated_count = 0

    for sec in cfg["sections"]:
        sec_id = sec["id"]
        sec_yue = SECTION_COPY_YUE.get(
            sec_id,
            {
                "short_label": sec["short_label"],
                "heading": sec["heading"],
                "spoken_intro": sec["spoken_intro"],
            },
        )
        stories = select_section_stories(
            section_cfg=sec,
            count=int(cfg["stories_per_section"]),
            min_words=int(cfg["target_words_min"]),
            max_words=int(cfg["target_words_max"]),
            seen_entries=seen_entries,
            seen_urls=seen_urls,
        )
        batch_inputs: list[str] = []
        for story in stories:
            batch_inputs.append(story["title"])
            batch_inputs.append(story["summary"])
        batch_outputs = translate_batch_to_cantonese(batch_inputs)
        zh_fallbacks: list[dict[str, str]] | None = None

        for idx, story in enumerate(stories):
            t_raw = batch_outputs[idx * 2] if idx * 2 < len(batch_outputs) else ""
            s_raw = batch_outputs[idx * 2 + 1] if idx * 2 + 1 < len(batch_outputs) else ""
            t_yue = polish_cantonese(t_raw, is_title=True) if t_raw else ""
            s_yue = polish_cantonese(s_raw, is_title=False) if s_raw else ""
            source_yue = OUTLET_NAMES_YUE.get(story["source"], story["source"])

            if not (t_yue and s_yue):
                if zh_fallbacks is None:
                    zh_fallbacks = fetch_zh_fallback_stories(sec_id, len(stories))
                if idx < len(zh_fallbacks):
                    fb = zh_fallbacks[idx]
                    t_yue = fb["title_yue"]
                    s_yue = fb["summary_yue"]
                    source_yue = fb["source_yue"]

            story["title_yue"] = t_yue if t_yue else story["spoken_title"]
            story["summary_yue"] = s_yue if s_yue else story["summary"]
            story["source_yue"] = source_yue
            if t_yue and s_yue:
                translated_count += 1

        sec_words = sum(s["word_count"] for s in stories) + len(sec["spoken_intro"].split())
        total_words += sec_words
        total_stories += len(stories)
        sections_out.append(
            {
                "id": sec_id,
                "short_label": sec["short_label"],
                "short_label_yue": sec_yue["short_label"],
                "heading": sec["heading"],
                "heading_yue": sec_yue["heading"],
                "spoken_intro": sec["spoken_intro"],
                "spoken_intro_yue": sec_yue["spoken_intro"],
                "stories": stories,
            }
        )
        print(f"[info] {sec['heading']}: {len(stories)} stories collected")

    # Add approximate intro + sign-off words
    total_words += 45
    listen_minutes = estimate_minutes(total_words, wpm=155)
    tz_abbr = now_local.strftime("%Z") or "UK"

    briefing = {
        "title": cfg["title"],
        "edition_label": f"Morning Edition · {now_local.strftime('%d %B %Y')}",
        "edition_label_yue": f"早晨版 · {now_local.year}年{now_local.month}月{now_local.day}日",
        "date_spoken": date_spoken,
        "date_yue": date_yue,
        "generated_at_iso": now_local.isoformat(),
        "updated_time_label": f"Updated {now_local.strftime('%H:%M')} {tz_abbr}",
        "updated_time_yue": f"更新於 {now_local.strftime('%H:%M')} {tz_abbr}",
        "total_stories": total_stories,
        "total_words": total_words,
        "estimated_minutes": listen_minutes,
        "cantonese_translated_count": translated_count,
        "sections": sections_out,
        "sign_off": (
            f"That concludes your morning news briefing for {date_spoken}. "
            "All original reporting links are listed below for further reading. "
            "Wishing you a calm and productive day."
        ),
        "sign_off_yue": (
            f"以上係 {date_yue} 嘅早晨新聞簡報。"
            "所有原文連結已列於頁面下方，方便你隨時查閱。祝你有美好嘅一日。"
        ),
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    rendered = render_html(briefing)
    OUTPUT_HTML.write_text(rendered, encoding="utf-8")
    OUTPUT_JSON.write_text(json.dumps(briefing, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[done] Wrote {OUTPUT_HTML} ({total_stories} stories, "
        f"{translated_count}/{total_stories} translated to Cantonese, ~{listen_minutes} min listen)"
    )


if __name__ == "__main__":
    build()
