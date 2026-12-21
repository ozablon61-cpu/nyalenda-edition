import calendar
import html
import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import feedparser
import httpx
import trafilatura
from bs4 import BeautifulSoup
from google import genai
from google.genai import types
from pydantic import BaseModel

try:
    from googlenewsdecoder import gnewsdecoder
except ImportError:
    gnewsdecoder = None

# --- Config ---
ROOT = Path(__file__).resolve().parent.parent
FEEDS_PATH = ROOT / "scripts" / "feeds.json"
OUT_DIR = ROOT / "public" / "data"
EDITIONS_DIR = OUT_DIR / "editions"

EAT = timezone(timedelta(hours=3))
KEEP_DAYS = 6  # Today + up to 5 previous days
MAX_WIRE_PER_DESK = 28
MAX_PREFETCH_CANDIDATES = 96
GEMINI_PACING_SECONDS = 13.5  # Safe for 5 RPM free tier across Flash/Helium

DEFAULT_GEMINI_MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-helium"),
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite"),
    "gemini-3.1-flash-lite",
]
GEMINI_POOL: list[str] = []
for _m in [
    *DEFAULT_GEMINI_MODELS,
    *os.environ.get("GEMINI_EXTRA_FALLBACKS", "").split(","),
]:
    _m = _m.strip()
    if _m and _m not in GEMINI_POOL:
        GEMINI_POOL.append(_m)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GROQ_MODELS",
        "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b",
    ).split(",")
    if m.strip()
]
GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"

REPO_URL = "https://github.com/ozablon61-cpu/nyalenda-edition"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
WIKIMEDIA_UA = f"NyalendaEdition/4.0 ({REPO_URL}; personal-noncommercial-reader)"

DESKS: list[tuple[str, str, str]] = [
    ("kisumu", "Kisumu & Nyanza", "Nyalenda, Kisumu City, JOOTRH, Maseno, Lake Victoria & Nyanza counties"),
    ("counties", "47 Counties", "Devolution, county budgets, drought, roads & local news across Kenya"),
    ("politics", "Kenya Politics", "Parliament, Executive, Judiciary, opposition & 2027 power plays"),
    ("business", "Business & Economy", "NSE, CBK, Treasury, M-Pesa, agriculture, markets & opportunities"),
    ("africa", "Africa & East Africa", "EAC neighbours, continental politics, security & analysis"),
    ("world", "World", "Americas, Europe, Asia, Middle East, diplomacy & climate"),
    ("medicine", "Medicine", "Clinical studies, paeds, therapeutics, MoH/SHA & Kenyan bedside caveats"),
    ("sports_ke", "KE & Africa Sports", "FKF Premier League, Harambee Stars, rugby, athletics, WRC & BAL"),
    ("sports_global", "Global Sports", "Football, Formula 1, NBA, tennis, athletics, cricket & rugby"),
    ("tech_craft", "Tech & Craft", "African tech, AI, web dev, smartphones, video & graphic production"),
    ("science_earth", "Science & Earth", "Space, physics, biology, geography, ecology & wildlife"),
    ("history", "History & Heritage", "Kenyan, African & world history, archaeology & heritage"),
    ("film_tv", "Film & TV", "Global & African cinema, Dune watch, directing & series"),
    ("music", "Music", "Kenya, East Africa, Afrobeats, hip-hop, R&B & global charts"),
    ("style_photo", "Style & Photo", "Fashion, menswear, streetwear, cameras, photojournalism & art"),
    ("books_ideas", "Books & Ideas", "Literature, essays, comics, manga, sociology & society"),
]

DESK_QUOTAS: dict[str, int] = {
    "kisumu": 3,
    "counties": 3,
    "politics": 3,
    "business": 3,
    "africa": 3,
    "world": 3,
    "medicine": 3,
    "sports_ke": 3,
    "sports_global": 4,
    "tech_craft": 3,
    "science_earth": 2,
    "history": 2,
    "film_tv": 2,
    "music": 2,
    "style_photo": 2,
    "books_ideas": 2,
}

DESK_VOICES: dict[str, str] = {
    "kisumu": "Local lakeside correspondent writing for readers in Nyalenda, Kisumu City, and Nyanza — grounded, concrete on wards/towns/institutions, zero boosterism.",
    "counties": "Devolution desk editor covering Kenya's 47 counties — focus on money, service delivery, infrastructure, county assemblies, and lived consequences outside Nairobi.",
    "politics": "Sharp Kenyan Sunday broadsheet political desk — lead with stakes, alliances, pressure points, who gains or sweats, and constitutional/institutional facts without taking partisan sides.",
    "business": "East African business & economy editor — concrete shillings/dollars/percentages strictly from the Facts, what it hits in households, SMEs, markets, or careers.",
    "africa": "Continental Africa & EAC desk — connect regional politics, borders, trade corridors, and security without Western clichés or flattening Africa into one country.",
    "world": "Foreign affairs desk — explain why a move in Washington, Brussels, Beijing, Gaza, or Kyiv actually matters globally and to East Africa where verified.",
    "medicine": "Clinical editor writing for a 4th-year MBChB student rotating at JOOTRH — lead with mechanism, study design, effect sizes strictly from Facts, and end with a blunt Ward-Side Verdict.",
    "sports_ke": "Kenyan & African sports desk — crisp match narratives, table/form context, tactics, federation politics, and athlete momentum.",
    "sports_global": "Global sports desk spanning Football, F1, NBA, athletics, rugby, tennis & cricket — vivid, sharp on tactics, championships, injuries, and rivalries.",
    "tech_craft": "Tech, engineering & creative craft editor — cut through hype, explain what changed practically for builders, phones, video editors, or designers.",
    "science_earth": "Science & natural history writer — explain how the finding works in plain, vivid prose without dumbing down the method or wildlife/ecological stakes.",
    "history": "Longform history essayist — situate discoveries, archives, and anniversaries with crisp chronology, human texture, and why the past echoes today.",
    "film_tv": "Film & television critic — sharp craft observations on directing, cinematography, writing, box office, or franchise momentum rather than PR blurbs.",
    "music": "Music journalist — concrete sound, cultural context, industry moves, charts, and honest framing across Kenyan, African, hip-hop, R&B, and global scenes.",
    "style_photo": "Fashion, photography & visual culture writer — examine silhouette, craft, optics, exhibition themes, and aesthetic shifts concretely.",
    "books_ideas": "Books, comics & ideas columnist — crisp engagement with argument, literary stakes, graphic storytelling, or sociological tension.",
}

CLUSTER_GROUPS = {
    "kisumu": "ke",
    "counties": "ke",
    "politics": "ke",
    "business": "biz",
    "africa": "intl",
    "world": "intl",
    "medicine": "med",
    "sports_ke": "sport",
    "sports_global": "sport",
    "tech_craft": "tech",
    "science_earth": "sci",
    "history": "hist",
    "film_tv": "cult",
    "music": "cult",
    "style_photo": "cult",
    "books_ideas": "cult",
}

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "over", "into", "after",
    "amid", "says", "said", "will", "are", "was", "were", "has", "have", "had",
    "been", "their", "about", "more", "than", "new", "out", "now", "all", "its",
    "how", "why", "what", "who", "when", "where", "here", "back", "live", "news",
    "report", "reports", "says", "update", "updates", "today", "week", "year",
    "years", "could", "would", "should", "against", "between", "under", "first",
    "last", "just", "two", "three", "four", "five", "kenya", "kenyan", "africa",
    "african", "video", "photos", "watch", "review", "read",
}

EDITORIAL_BANS = (
    "NEVER use AI clichés: 'amid growing', 'remains to be seen', 'underscores', "
    "'sparked debate', 'delve', 'pivotal', 'landscape', 'testament', 'navigating', "
    "'crucial', 'notably', 'in a move that', 'marks a significant', 'only time will tell', "
    "'rapidly evolving', 'tapestry', 'beacon', 'shines a light'. "
    "NEVER invent quotes, speaker names, statistics, dates, or prices absent from Facts. "
    "Do NOT copy source sentences verbatim."
)


# --- Flat Pydantic Schemas ---
class StorySection(BaseModel):
    crosshead: str
    paragraphs: list[str]


class BroadsheetStory(BaseModel):
    slot: int
    tag: str
    headline: str
    subhead: str
    sections: list[StorySection]
    pull_line: str
    players_and_stakes: list[str]
    by_the_numbers: list[str]
    what_to_watch: str
    wikimedia_query: str


class MedicineBroadsheetStory(BaseModel):
    slot: int
    tag: str
    headline: str
    subhead: str
    sections: list[StorySection]
    pull_line: str
    key_facts: list[str]
    by_the_numbers: list[str]
    caveat_cost_kenya: str
    caveat_safety: str
    ward_verdict: str
    what_to_watch: str
    wikimedia_query: str


class DeskDraft(BaseModel):
    stories: list[BroadsheetStory]


class MedicineDeskDraft(BaseModel):
    stories: list[MedicineBroadsheetStory]


class LeadDraft(BaseModel):
    front_headline: str
    editors_note: str
    lead: BroadsheetStory
    why_it_matters: str
    key_facts: list[str]


class KiswahiliCorner(BaseModel):
    title: str
    paragraphs: list[str]
    dholuo_note: str


class QuizItem(BaseModel):
    question: str
    options: list[str]
    answer_index: int
    explanation: str


class WrapDraft(BaseModel):
    rapid_briefs: list[str]
    kiswahili_corner: KiswahiliCorner
    meme_title: str
    meme_explainer: str
    quiz: list[QuizItem]
    audio_script: str


# --- Text & Normalization Helpers ---
def clean_text(raw: str, max_len: int = 460) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(html.unescape(raw), "html.parser")
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return text


def norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())[:72]


def title_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9]{3,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def flatten_sections(sections: list[StorySection]) -> list[str]:
    out: list[str] = []
    for sec in sections:
        for p in sec.paragraphs:
            s = p.strip()
            if s:
                out.append(s)
    return out


def count_words(paragraphs: list[str]) -> int:
    return len(" ".join(paragraphs).split())


def parse_entry_dt(entry: Any) -> datetime | None:
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not parsed:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    except Exception:
        return None


def extract_rss_image(entry: Any) -> str:
    for key in ("media_content", "media_thumbnail"):
        items = getattr(entry, key, None) or []
        for item in items:
            url = item.get("url", "")
            if url.startswith("http") and not url.lower().endswith(".svg"):
                return url

    for enc in getattr(entry, "enclosures", None) or []:
        url = enc.get("href") or enc.get("url") or ""
        mime = (enc.get("type") or "").lower()
        if url.startswith("http") and (
            "image" in mime or re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I)
        ):
            return url

    html_blobs = [getattr(entry, "summary", ""), getattr(entry, "description", "")]
    for content in getattr(entry, "content", None) or []:
        html_blobs.append(content.get("value", ""))

    for blob in html_blobs:
        if "<img" not in (blob or ""):
            continue
        soup = BeautifulSoup(blob, "html.parser")
        img = soup.find("img")
        if img and img.get("src", "").startswith("http"):
            src = img["src"]
            if not any(bad in src.lower() for bad in ("pixel", "tracker", "1x1", ".svg")):
                return src
    return ""


# --- Feed Fetching (Direct parallel + Google News paced sequential) ---
def fetch_one_feed(
    section: str, spec: dict[str, Any], now_utc: datetime, now_eat: datetime
) -> tuple[str, str, list[dict[str, Any]], str]:
    name = spec["name"]
    url = spec["url"]
    feed_type = spec.get("type", "rss")
    max_items = spec.get("max_items", 7)
    max_age = spec.get("max_age_hours", 120)
    rows: list[dict[str, Any]] = []

    resp = None
    last_err = ""
    for attempt in range(2):
        try:
            with httpx.Client(
                timeout=13.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}
            ) as client:
                r = client.get(url)
                if r.status_code == 429 and attempt == 0:
                    time.sleep(8.0)
                    continue
                r.raise_for_status()
                resp = r
                break
        except Exception as exc:
            last_err = str(exc)
            if attempt == 0 and "429" in last_err:
                time.sleep(8.0)
                continue
            break

    if resp is None:
        return section, name, [], last_err or "request failed"

    parsed = feedparser.parse(resp.text)
    for entry in parsed.entries:
        if len(rows) >= max_items:
            break
        link = (getattr(entry, "link", "") or "").strip()
        title = clean_text(getattr(entry, "title", ""), 210)
        if not link or not title:
            continue

        publisher = name
        if feed_type == "google_news":
            src_obj = getattr(entry, "source", None)
            src_title = (
                src_obj.get("title", "")
                if isinstance(src_obj, dict)
                else getattr(src_obj, "title", "")
            ).strip()
            if src_title:
                publisher = src_title
                suffix = f" - {src_title}"
                if title.endswith(suffix):
                    title = title[: -len(suffix)].strip()

        dt = parse_entry_dt(entry)
        if dt and (now_utc - dt) > timedelta(hours=max_age):
            continue

        summary_raw = getattr(entry, "summary", "") or getattr(entry, "description", "")
        snippet = clean_text(summary_raw, 400)
        if feed_type == "google_news":
            if norm_key(snippet)[:35] == norm_key(title)[:35] or len(snippet) < 42:
                snippet = ""

        img_url = extract_rss_image(entry)
        rows.append(
            {
                "section_hint": section,
                "beat_hint": name,
                "source_name": publisher,
                "feed_type": feed_type,
                "title": title,
                "url": link,
                "summary": snippet,
                "ts": int(dt.timestamp()) if dt else 0,
                "published": (
                    dt.astimezone(EAT).strftime("%d %b, %H:%M EAT")
                    if dt
                    else now_eat.strftime("%d %b")
                ),
                "image_url": img_url,
                "image_credit": publisher if img_url else "",
            }
        )
    return section, name, rows, ""


def fetch_all_feeds(config: dict[str, Any], now_eat: datetime) -> list[dict[str, Any]]:
    now_utc = datetime.now(timezone.utc)
    rss_jobs: list[tuple[str, dict[str, Any]]] = []
    gnews_jobs: list[tuple[str, dict[str, Any]]] = []
    for section, feeds in config["sections"].items():
        for spec in feeds:
            if spec.get("type", "rss") == "google_news":
                gnews_jobs.append((section, spec))
            else:
                rss_jobs.append((section, spec))

    raw_rows: list[dict[str, Any]] = []
    print(f"[RSS] Fetching {len(rss_jobs)} direct feeds in parallel...")
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(fetch_one_feed, sec, spec, now_utc, now_eat) for sec, spec in rss_jobs]
        for fut in as_completed(futs):
            sec, name, rows, err = fut.result()
            if err:
                print(f"[SKIP] {sec:14s} | {name:28s} | {err}")
            else:
                print(f"[OK]   {sec:14s} | {name:28s} | +{len(rows)}")
                raw_rows.extend(rows)

    print(f"[GNEWS] Fetching {len(gnews_jobs)} Google News feeds sequentially (1.5s pacing)...")
    for idx, (sec, spec) in enumerate(gnews_jobs):
        if idx > 0:
            time.sleep(1.5)
        sec_out, name, rows, err = fetch_one_feed(sec, spec, now_utc, now_eat)
        if err:
            print(f"[SKIP] {sec_out:14s} | {name:28s} | {err}")
        else:
            print(f"[OK]   {sec_out:14s} | {name:28s} | +{len(rows)}")
            raw_rows.extend(rows)

    raw_rows.sort(key=lambda r: r["ts"], reverse=True)
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for r in raw_rows:
        tkey = norm_key(r["title"])
        if r["url"] in seen_urls or tkey in seen_titles or len(tkey) < 8:
            continue
        seen_urls.add(r["url"])
        seen_titles.add(tkey)
        r["id"] = len(candidates)
        r["tokens"] = title_tokens(r["title"])
        candidates.append(r)

    print(f"[RSS] Total unique fresh stories captured: {len(candidates)}")
    return candidates


# --- Multi-Source Event Clustering ---
def build_clusters(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    desk_only = [c for c in candidates if c["section_hint"] not in {"fun", "kiswahili"}]

    for cand in desk_only:
        c_group = CLUSTER_GROUPS.get(cand["section_hint"], cand["section_hint"])
        toks = cand["tokens"]
        matched_cluster = None
        best_score = 0.0

        if len(toks) >= 3:
            for cl in clusters:
                if cl["group"] != c_group:
                    continue
                inter = len(toks & cl["tokens"])
                if inter < 3:
                    continue
                union = len(toks | cl["tokens"])
                jaccard = inter / max(1, union)
                overlap = inter / max(1, min(len(toks), len(cl["tokens"])))
                if jaccard >= 0.40 or (inter >= 4 and overlap >= 0.62):
                    score = jaccard + overlap
                    if score > best_score:
                        best_score = score
                        matched_cluster = cl

        if matched_cluster is not None:
            matched_cluster["items"].append(cand)
            matched_cluster["tokens"] |= toks
        else:
            clusters.append(
                {
                    "group": c_group,
                    "primary": cand,
                    "items": [cand],
                    "tokens": set(toks),
                }
            )

    multi = 0
    for cl in clusters:
        # Prefer direct RSS or richest snippet as primary representative
        cl["items"].sort(
            key=lambda x: (
                1 if x["feed_type"] == "rss" else 0,
                len(x["summary"]),
                1 if x["image_url"] else 0,
                x["ts"],
            ),
            reverse=True,
        )
        cl["primary"] = cl["items"][0]
        if len(cl["items"]) > 1:
            multi += 1

    print(f"[CLUSTER] Built {len(clusters)} event clusters ({multi} backed by 2+ outlets).")
    return clusters


# --- Pre-Fetch Full Text Before Choosing Anchors ---
def decode_google_url(url: str) -> str:
    if "news.google.com" not in url or gnewsdecoder is None:
        return url
    try:
        res = gnewsdecoder(url, interval=0.15)
        if res.get("success") and res.get("decoded_url"):
            return res["decoded_url"]
    except Exception:
        pass
    return url


def extract_og_image(html_text: str, base_url: str) -> str:
    try:
        soup = BeautifulSoup(html_text[:120000], "html.parser")
        for prop in ("og:image", "og:image:url", "twitter:image"):
            tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
            if tag and tag.get("content"):
                return urljoin(base_url, tag["content"].strip())
    except Exception:
        pass
    return ""


def enrich_one(cand: dict[str, Any]) -> dict[str, Any]:
    real_url = decode_google_url(cand["url"])
    full_text = ""
    img_url = cand["image_url"]
    img_credit = cand["image_credit"]

    if real_url.startswith("http") and "news.google.com" not in real_url:
        try:
            with httpx.Client(
                timeout=8.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}
            ) as client:
                resp = client.get(real_url)
                ctype = resp.headers.get("content-type", "").lower()
                if resp.status_code == 200 and "text/html" in ctype:
                    html_text = resp.text
                    extracted = trafilatura.extract(
                        html_text,
                        url=str(resp.url),
                        favor_precision=True,
                        include_comments=False,
                        include_tables=False,
                        deduplicate=True,
                    )
                    if extracted and len(extracted.strip()) >= 320:
                        full_text = re.sub(r"\n{3,}", "\n\n", extracted.strip())[:4500]
                    if not img_url:
                        og = extract_og_image(html_text, str(resp.url))
                        if og:
                            img_url = og
                            img_credit = cand["source_name"]
        except Exception:
            pass

    return {
        "id": cand["id"],
        "real_url": real_url,
        "full_text": full_text,
        "has_full_text": bool(full_text),
        "text_len": len(full_text),
        "image_url": img_url,
        "image_credit": img_credit,
    }


def pre_score_cluster(cl: dict[str, Any], now_ts: int) -> float:
    p = cl["primary"]
    sources = {x["source_name"] for x in cl["items"]}
    age_h = max(0.0, (now_ts - p["ts"]) / 3600.0) if p["ts"] else 48.0
    freshness = max(0.0, 18.0 - (age_h * 0.18))
    return (
        min(len(sources), 4) * 28.0
        + (16.0 if p["feed_type"] == "rss" else 0.0)
        + (10.0 if len(p["summary"]) >= 120 else 0.0)
        + (6.0 if p["image_url"] else 0.0)
        + freshness
    )


def prefetch_pool(clusters: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    now_ts = int(datetime.now(timezone.utc).timestamp())
    by_desk: dict[str, list[dict[str, Any]]] = {}
    for cl in clusters:
        sec = cl["primary"]["section_hint"]
        by_desk.setdefault(sec, []).append(cl)

    targets: dict[int, dict[str, Any]] = {}
    for key, _, _ in DESKS:
        desk_cls = sorted(
            by_desk.get(key, []),
            key=lambda c: pre_score_cluster(c, now_ts),
            reverse=True,
        )
        per_desk_cap = max(5, DESK_QUOTAS[key] * 2)
        for cl in desk_cls[:per_desk_cap]:
            # Primary item + up to 1 secondary outlet for multi-source clusters
            for item in cl["items"][:2]:
                if len(targets) >= MAX_PREFETCH_CANDIDATES:
                    break
                targets[item["id"]] = item

    print(f"[FETCH] Pre-fetching full text in memory for {len(targets)} candidate URLs...")
    enriched: dict[int, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(enrich_one, c): cid for cid, c in targets.items()}
        for fut in as_completed(futs):
            cid = futs[fut]
            try:
                enriched[cid] = fut.result()
            except Exception:
                c = targets[cid]
                enriched[cid] = {
                    "id": cid,
                    "real_url": c["url"],
                    "full_text": "",
                    "has_full_text": False,
                    "text_len": 0,
                    "image_url": c["image_url"],
                    "image_credit": c["image_credit"],
                }

    hits = sum(1 for v in enriched.values() if v["has_full_text"])
    print(f"[FETCH] Full article text extracted for {hits}/{len(targets)} candidate URLs.")
    return enriched


def final_score_cluster(cl: dict[str, Any], enriched: dict[int, dict[str, Any]], now_ts: int) -> float:
    base = pre_score_cluster(cl, now_ts)
    best_text = max((enriched.get(x["id"], {}).get("text_len", 0) for x in cl["items"]), default=0)
    has_img = any(
        (enriched.get(x["id"], {}).get("image_url") or x["image_url"]) for x in cl["items"]
    )
    text_bonus = 48.0 if best_text >= 900 else (34.0 if best_text >= 320 else 0.0)
    return base + text_bonus + (8.0 if has_img else 0.0)


def cluster_is_rich(cl: dict[str, Any], enriched: dict[int, dict[str, Any]]) -> bool:
    sources = {x["source_name"] for x in cl["items"]}
    best_text = max((enriched.get(x["id"], {}).get("text_len", 0) for x in cl["items"]), default=0)
    return best_text >= 320 or len(sources) >= 2


def select_edition_clusters(
    clusters: list[dict[str, Any]], enriched: dict[int, dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, list[dict[str, Any]]]]:
    now_ts = int(datetime.now(timezone.utc).timestamp())
    scored = sorted(
        clusters,
        key=lambda cl: final_score_cluster(cl, enriched, now_ts),
        reverse=True,
    )

    # Pick strongest overall Cover Lead from high-stakes desks
    lead_desks = {"politics", "kisumu", "business", "world", "africa", "medicine"}
    lead_cl = next(
        (cl for cl in scored if cl["primary"]["section_hint"] in lead_desks and cluster_is_rich(cl, enriched)),
        None,
    )
    if not lead_cl:
        lead_cl = next((cl for cl in scored if cl["primary"]["section_hint"] in lead_desks), scored[0] if scored else None)

    used_ids: set[int] = set()
    if lead_cl:
        for x in lead_cl["items"]:
            used_ids.add(x["id"])

    selected: dict[str, list[dict[str, Any]]] = {}
    for key, _, _ in DESKS:
        quota = DESK_QUOTAS[key]
        pool_cls = [
            cl
            for cl in scored
            if cl["primary"]["section_hint"] == key
            and all(x["id"] not in used_ids for x in cl["items"])
        ]
        chosen: list[dict[str, Any]] = []
        used_beats: set[str] = set()

        # Pass A: Beat diversity (ensures Football + F1 + NBA + Other in sports_global, etc.)
        if key == "sports_global":
            sport_buckets = [
                ("football", ("football",)),
                ("f1", ("formula 1", "f1")),
                ("nba", ("nba",)),
                ("other", ("athletics", "rugby", "tennis", "cricket", "sport all")),
            ]
            for _, kws in sport_buckets:
                match = next(
                    (
                        cl
                        for cl in pool_cls
                        if cl not in chosen
                        and any(k in cl["primary"]["beat_hint"].lower() for k in kws)
                    ),
                    None,
                )
                if match and len(chosen) < quota:
                    chosen.append(match)
                    used_beats.add(match["primary"]["beat_hint"])
        else:
            for cl in pool_cls:
                if len(chosen) >= quota:
                    break
                beat = cl["primary"]["beat_hint"]
                if beat not in used_beats:
                    chosen.append(cl)
                    used_beats.add(beat)

        # Pass B: Fill remaining slots by highest score
        for cl in pool_cls:
            if len(chosen) >= quota:
                break
            if cl not in chosen:
                chosen.append(cl)

        for cl in chosen:
            for x in cl["items"]:
                used_ids.add(x["id"])
        selected[key] = chosen

    return lead_cl, selected


# --- Dual-Provider Resilient Writer (Gemini Pool -> Groq Free Fallback) ---
def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _call_groq_json(prompt_for_groq: str, schema: Any, label: str) -> Any:
    if not GROQ_API_KEY or not GROQ_MODELS:
        raise RuntimeError("GROQ_API_KEY not configured")

    schema_hint = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    clipped_prompt = prompt_for_groq[:15500]  # Keep comfortably inside free-tier 8K TPM
    sys_msg = (
        "You are a veteran Kenyan broadsheet journalist. Return ONLY valid JSON strictly "
        "matching this JSON Schema. Do not add markdown fences or commentary.\n"
        f"SCHEMA: {schema_hint}"
    )

    last_err: Exception | None = None
    for model_id in GROQ_MODELS:
        try:
            print(f"[GROQ] {label} -> {model_id}")
            with httpx.Client(timeout=45.0) as client:
                r = client.post(
                    GROQ_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {GROQ_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model_id,
                        "messages": [
                            {"role": "system", "content": sys_msg},
                            {"role": "user", "content": clipped_prompt},
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.45,
                        "max_completion_tokens": 3800,
                    },
                )
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"]
                return schema.model_validate_json(_strip_json_fences(content))
        except Exception as exc:
            last_err = exc
            print(f"[GROQ WARN] {label} ({model_id}): {exc}")
            time.sleep(3.0)
    raise RuntimeError(f"Groq failed for {label}: {last_err}")


def generate_structured(
    client: genai.Client,
    prompt: str,
    schema: Any,
    label: str,
    groq_prompt: str | None = None,
) -> tuple[Any, str]:
    last_err: Exception | None = None
    waits = [8, 16, 26, 38, 0]
    dead_models: list[str] = []

    for idx, wait_s in enumerate(waits):
        active_pool = [m for m in GEMINI_POOL if m not in dead_models]
        if not active_pool:
            break
        model_id = active_pool[idx % len(active_pool)]
        try:
            print(f"[AI] {label} -> {model_id} (try {idx + 1}/{len(waits)})")
            resp = client.models.generate_content(
                model=model_id,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            parsed = schema.model_validate_json(_strip_json_fences(resp.text))
            if GEMINI_POOL[0] != model_id:
                GEMINI_POOL.remove(model_id)
                GEMINI_POOL.insert(0, model_id)
            return parsed, f"gemini:{model_id}"
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            print(f"[AI WARN] {label} ({model_id}): {msg[:260]}")
            if any(tok in msg for tok in ("401", "API_KEY_INVALID")):
                raise
            if any(tok in msg for tok in ("404", "NOT_FOUND", "not supported")):
                dead_models.append(model_id)
                continue
            if wait_s > 0:
                pause = wait_s + random.uniform(0.0, 3.0)
                print(f"[AI WAIT] Sleeping {pause:.1f}s...")
                time.sleep(pause)

    # Remove permanently dead models globally for rest of run
    for dm in dead_models:
        if dm in GEMINI_POOL:
            GEMINI_POOL.remove(dm)

    if GROQ_API_KEY:
        parsed = _call_groq_json(groq_prompt or prompt, schema, label)
        return parsed, "groq"

    raise RuntimeError(f"All models failed for {label}: {last_err}")


def fetch_wikimedia_image(client: httpx.Client, query: str) -> tuple[str, str]:
    clean_q = re.sub(r"[^a-zA-Z0-9\s-]", "", query).strip()
    if not clean_q:
        return "", ""
    try:
        resp = client.get(
            "[https://commons.wikimedia.org/w/api.php](https://commons.wikimedia.org/w/api.php)",
            params={
                "action": "query",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": f"{clean_q} filetype:bitmap",
                "gsrlimit": "4",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": "960",
                "format": "json",
            },
            headers={"User-Agent": WIKIMEDIA_UA},
            timeout=10.0,
        )
        pages = resp.json().get("query", {}).get("pages", {})
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            img_url = info.get("thumburl") or info.get("url") or ""
            if not img_url or img_url.lower().endswith((".svg", ".tif", ".tiff", ".pdf")):
                continue
            meta = info.get("extmetadata") or {}
            artist = clean_text((meta.get("Artist") or {}).get("value", ""), 50)
            lic = (meta.get("LicenseShortName") or {}).get("value", "CC")
            credit = f"Wikimedia Commons ({artist}, {lic})" if artist else f"Wikimedia Commons ({lic})"
            return img_url, credit
    except Exception:
        pass
    return "", ""


# --- Fact Block Formatting ---
def format_cluster_facts(
    cl: dict[str, Any],
    enriched: dict[int, dict[str, Any]],
    slot: int,
    max_chars_per_doc: int = 3400,
    is_lead: bool = False,
) -> str:
    p = cl["primary"]
    rich = cluster_is_rich(cl, enriched)
    sources = list(dict.fromkeys(x["source_name"] for x in cl["items"]))
    target_len = (
        "650–800 words (4 sections, 6–8 paragraphs total)"
        if (is_lead and rich)
        else (
            "420–560 words (3 sections, 4–5 paragraphs total)"
            if rich
            else "110–180 words HONEST BRIEF (1–2 short sections; do NOT pad or fabricate)"
        )
    )
    parts = [
        f"=== SLOT {slot} ===",
        f"Beat: {p['beat_hint']} | Outlets ({len(sources)}): {', '.join(sources)} | Published: {p['published']}",
        f"Material Quality: {'RICH MULTI-SOURCE / FULL TEXT' if rich else 'HEADLINE/SNIPPET ONLY'}",
        f"Target Depth: {target_len}",
    ]
    for i, item in enumerate(cl["items"][:3]):
        enr = enriched.get(item["id"], {})
        body = enr.get("full_text") or item["summary"] or ""
        if body:
            body = body[: (max_chars_per_doc if i == 0 else 1800)]
            label = "FULL TEXT" if enr.get("has_full_text") else "SNIPPET"
            parts.append(f"[{item['source_name']} — {label}] Headline: {item['title']}\n{body}")
        else:
            parts.append(f"[{item['source_name']} — HEADLINE ONLY] {item['title']}")
    return "\n".join(parts)


# --- Hydration & Honest Fallbacks ---
def hydrate_story(
    draft: Any,
    cl: dict[str, Any],
    enriched: dict[int, dict[str, Any]],
    wiki_client: httpx.Client,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    p = cl["primary"]
    enr = enriched.get(p["id"], {})
    img_url = enr.get("image_url") or p["image_url"]
    img_credit = enr.get("image_credit") or p["image_credit"]
    if not img_url:
        for alt in cl["items"][1:]:
            ae = enriched.get(alt["id"], {})
            if ae.get("image_url") or alt["image_url"]:
                img_url = ae.get("image_url") or alt["image_url"]
                img_credit = ae.get("image_credit") or alt["image_credit"]
                break
    if not img_url:
        img_url, img_credit = fetch_wikimedia_image(wiki_client, getattr(draft, "wikimedia_query", ""))

    secs = [
        {
            "crosshead": s.crosshead.strip(),
            "paragraphs": [px.strip() for px in s.paragraphs if px.strip()],
        }
        for s in draft.sections
        if any(px.strip() for px in s.paragraphs)
    ]
    flat_paras = flatten_sections(draft.sections)
    wc = count_words(flat_paras)
    preview = flat_paras[0] if flat_paras else p["summary"]
    if len(preview) > 220:
        preview = preview[:219].rsplit(" ", 1)[0] + "…"

    related_sources = [
        {
            "source_name": x["source_name"],
            "title": x["title"],
            "url": enriched.get(x["id"], {}).get("real_url") or x["url"],
        }
        for x in cl["items"][:4]
    ]
    unique_outlets = list(dict.fromkeys(x["source_name"] for x in cl["items"]))

    item: dict[str, Any] = {
        "id": f"f-{p['id']}",
        "tag": draft.tag.strip() or p["beat_hint"],
        "headline": draft.headline.strip() or p["title"],
        "subhead": draft.subhead.strip(),
        "summary": preview,
        "sections": secs,
        "paragraphs": flat_paras,
        "pull_quote": getattr(draft, "pull_line", "").strip(),
        "players_and_stakes": [x.strip() for x in getattr(draft, "players_and_stakes", []) if x.strip()],
        "by_the_numbers": [x.strip() for x in getattr(draft, "by_the_numbers", []) if x.strip()],
        "what_to_watch": getattr(draft, "what_to_watch", "").strip(),
        "word_count": wc,
        "read_time_min": max(1, round(wc / 190)),
        "source_count": len(unique_outlets),
        "related_sources": related_sources,
        "source_full_text_used": any(enriched.get(x["id"], {}).get("has_full_text") for x in cl["items"]),
        "source_name": p["source_name"],
        "url": enr.get("real_url") or p["url"],
        "published": p["published"],
        "image_url": img_url,
        "image_credit": img_credit,
        "image_alt": draft.headline.strip() or p["title"],
    }
    if extra:
        item.update(extra)
    return item


def split_excerpt(text: str, max_paras: int = 2) -> list[str]:
    if not text:
        return []
    parts = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    if len(parts) <= 1 and len(text) > 250:
        sents = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
        cur, chunks = "", []
        for s in sents:
            if len(cur) + len(s) > 280 and cur:
                chunks.append(cur.strip())
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            chunks.append(cur.strip())
        parts = chunks
    return [p[:319].rsplit(" ", 1)[0] + "…" if len(p) > 320 else p for p in parts[:max_paras]]


def make_fallback_story(
    cl: dict[str, Any],
    enriched: dict[int, dict[str, Any]],
    wiki_client: httpx.Client,
    tag_label: str,
    is_lead: bool = False,
    is_med: bool = False,
) -> dict[str, Any]:
    p = cl["primary"]
    enr = enriched.get(p["id"], {})
    raw_body = enr.get("full_text") or p["summary"] or ""
    paras = split_excerpt(raw_body, max_paras=2)
    if not paras:
        paras = [
            f"Reported by {p['source_name']} ({p['published']}). "
            "Open the original source link below to read the complete article."
        ]

    img_url = enr.get("image_url") or p["image_url"]
    img_credit = enr.get("image_credit") or p["image_credit"]
    if not img_url:
        img_url, img_credit = fetch_wikimedia_image(wiki_client, " ".join(p["title"].split()[:4]))

    wc = count_words(paras)
    related_sources = [
        {
            "source_name": x["source_name"],
            "title": x["title"],
            "url": enriched.get(x["id"], {}).get("real_url") or x["url"],
        }
        for x in cl["items"][:4]
    ]
    item: dict[str, Any] = {
        "id": f"f-{p['id']}",
        "tag": f"{tag_label} · EXCERPT",
        "headline": p["title"],
        "subhead": f"From {p['source_name']} — AI desk write-up skipped during rate-limit/503 failover.",
        "summary": paras[0][:219].rsplit(" ", 1)[0] + "…" if len(paras[0]) > 220 else paras[0],
        "sections": [{"crosshead": "", "paragraphs": paras}],
        "paragraphs": paras,
        "pull_quote": "",
        "players_and_stakes": [],
        "by_the_numbers": [],
        "what_to_watch": "",
        "word_count": wc,
        "read_time_min": max(1, round(wc / 190)),
        "source_count": len(dict.fromkeys(x["source_name"] for x in cl["items"])),
        "related_sources": related_sources,
        "source_full_text_used": bool(enr.get("has_full_text")),
        "source_name": p["source_name"],
        "url": enr.get("real_url") or p["url"],
        "published": p["published"],
        "image_url": img_url,
        "image_credit": img_credit,
        "image_alt": p["title"],
    }
    if is_lead:
        item["why_it_matters"] = "Open the linked reports below for complete coverage while the AI desk recovers."
        item["key_facts"] = [f"Source: {p['source_name']} ({p['published']})"]
    if is_med:
        item["key_facts"] = [f"Reported by {p['source_name']} ({p['published']})."]
        item["caveat_cost_kenya"] = "Automated Kenya cost/SHA note unavailable this run — verify with Kenyan MoH guidelines and hospital formulary."
        item["caveat_safety"] = "Read the primary study before applying any finding clinically; excerpts omit critical exclusions and dosing nuance."
        item["ward_verdict"] = "Treat as headline awareness only until reviewing the source paper."
    return item


def build_wire_item(cand: dict[str, Any], desk_key: str) -> dict[str, Any]:
    return {
        "id": f"w-{cand['id']}",
        "desk": desk_key,
        "beat": cand["beat_hint"],
        "title": cand["title"],
        "snippet": cand["summary"],
        "source_name": cand["source_name"],
        "url": cand["url"],
        "published": cand["published"],
        "ts": cand["ts"],
        "image_url": cand["image_url"],
    }


def write_edition(edition: dict[str, Any], edition_date: str, desks_ok: int, total_calls: int) -> None:
    EDITIONS_DIR.mkdir(parents=True, exist_ok=True)
    edition_path = EDITIONS_DIR / f"{edition_date}.json"
    latest_path = OUT_DIR / "latest.json"
    index_path = OUT_DIR / "index.json"

    payload = json.dumps(edition, ensure_ascii=False, indent=2)
    edition_path.write_text(payload, encoding="utf-8")
    latest_path.write_text(payload, encoding="utf-8")

    files = sorted(EDITIONS_DIR.glob("*.json"), reverse=True)
    for old in files[KEEP_DAYS:]:
        old.unlink(missing_ok=True)
    files = files[:KEEP_DAYS]

    index_items = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            meta = data.get("meta", {})
            index_items.append(
                {
                    "date": meta.get("date", f.stem),
                    "day_label": meta.get("day_label", ""),
                    "front_headline": meta.get("front_headline", ""),
                    "total_features": meta.get("total_features", 0),
                    "total_wire": meta.get("total_wire", 0),
                    "pullout_title": meta.get("front_headline", "Complete Edition"),
                    "file": f"data/editions/{f.name}",
                }
            )
        except Exception:
            continue
    index_path.write_text(json.dumps(index_items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[DONE] Saved {edition_path.name}: {edition['meta']['total_features']} features, "
        f"{edition['meta']['total_wire']} wire items, {desks_ok}/{total_calls} AI calls OK."
    )


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("ERROR: Set GEMINI_API_KEY in environment or GitHub Secrets.")

    now_eat = datetime.now(EAT)
    edition_date = now_eat.strftime("%Y-%m-%d")
    config = json.loads(FEEDS_PATH.read_text(encoding="utf-8-sig"))

    print(
        f"[CONFIG] Gemini pool: {GEMINI_POOL} | "
        f"Groq fallback: {'ENABLED' if GROQ_API_KEY else 'disabled (no GROQ_API_KEY)'}"
    )

    candidates = fetch_all_feeds(config, now_eat)
    if len(candidates) < 25:
        raise SystemExit(f"ERROR: Too few RSS candidates fetched ({len(candidates)}).")

    clusters = build_clusters(candidates)
    enriched = prefetch_pool(clusters)
    lead_cl, selected_cls = select_edition_clusters(clusters, enriched)

    if not lead_cl:
        raise SystemExit("ERROR: No lead cluster available.")

    client = genai.Client()
    ai_ok = 0
    total_calls = 1 + len(DESKS) + 1  # Lead + 16 desks + Wrap
    featured_ids: set[int] = {x["id"] for x in lead_cl["items"]}
    for cls in selected_cls.values():
        for cl in cls:
            featured_ids.update(x["id"] for x in cl["items"])

    with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as wiki_client:
        # --- 1. Cover Story (Dedicated Call) ---
        lead_facts = format_cluster_facts(lead_cl, enriched, slot=0, max_chars_per_doc=4200, is_lead=True)
        lead_prompt = f"""You are the Editor-in-Chief writing the front-page Cover Story for "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).
{EDITORIAL_BANS}

STRUCTURE:
- front_headline: 2–7 word punchy display cover line (broadsheet front-page punch).
- editors_note: 2–3 direct, grounded sentences introducing tonight's 16-desk edition.
- lead (slot=0): Follow Target Depth strictly. First section has crosshead="" (opening hook lead); subsequent sections have crisp 2–4 word bold crossheads.
- pull_line: 1 sharp analytical sentence in the paper's voice (NOT a fabricated quote from a person).
- players_and_stakes: 3–4 crisp bullets ("Name/Institution: what they want or stand to lose").
- by_the_numbers: verified figures from Facts only (or [] if none).
- what_to_watch: 1 concrete sentence on next step/date/tension (do not invent dates).
- why_it_matters: 1–2 direct sentences on why this hits Kenya, Kisumu, or the wider world.
- key_facts: 4 crisp factual bullets strictly from Facts.
- wikimedia_query: 2–4 concrete nouns for photo fallback.

FACTS:
{lead_facts}
"""
        lead_groq_prompt = lead_prompt[:14000]
        lead_story = None
        front_headline = ""
        editors_note = ""
        try:
            lead_res, provider = generate_structured(client, lead_prompt, LeadDraft, "Cover Lead", lead_groq_prompt)
            print(f"[COVER OK] via {provider}")
            ai_ok += 1
            front_headline = lead_res.front_headline.strip()
            editors_note = lead_res.editors_note.strip()
            lead_story = hydrate_story(
                lead_res.lead,
                lead_cl,
                enriched,
                wiki_client,
                {
                    "why_it_matters": lead_res.why_it_matters.strip(),
                    "key_facts": [k.strip() for k in lead_res.key_facts if k.strip()],
                },
            )
        except Exception as exc:
            print(f"[COVER FALLBACK] {exc}")
            lead_story = make_fallback_story(lead_cl, enriched, wiki_client, "COVER", is_lead=True)
            front_headline = lead_story["headline"]

        # --- 2. All 16 Dedicated Desk Writer Calls ---
        desks_out: dict[str, Any] = {}
        total_features = 1
        total_wire = 0
        desk_headlines_summary: list[str] = [f"COVER: {lead_story['headline']}"]

        for key, label, subtitle in DESKS:
            cls = selected_cls.get(key, [])
            feats: list[dict[str, Any]] = []
            if cls:
                time.sleep(GEMINI_PACING_SECONDS)
                fact_blocks = "\n\n".join(
                    format_cluster_facts(cl, enriched, slot=i, max_chars_per_doc=3000)
                    for i, cl in enumerate(cls)
                )
                groq_blocks = "\n\n".join(
                    format_cluster_facts(cl, enriched, slot=i, max_chars_per_doc=1400)
                    for i, cl in enumerate(cls)
                )
                voice = DESK_VOICES[key]

                if key == "medicine":
                    desk_prompt = f"""You are the Medicine Desk Editor for "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).
VOICE: {voice}
{EDITORIAL_BANS}

Write EXACTLY {len(cls)} stories matching slot 0..{len(cls)-1}.
- Follow each slot's Target Depth strictly. First section crosshead="" (strong clinical hook); later sections use 2–4 word crossheads (e.g. "What Was Tested", "Numbers That Count", "Caveats").
- Headline: 3–8 word sharp clinical display headline.
- key_facts: 3 concise evidence bullets from Facts.
- by_the_numbers: verified trial/cohort numbers only (or []).
- caveat_cost_kenya: 2–3 practical sentences on generic availability, cost barriers, SHA/SHIF context & feasibility at a Kenyan Level 4/5 public hospital (never invent exact shilling prices).
- caveat_safety: 2–3 sentences on diagnostic/therapeutic pitfalls, exclusions, or monitoring boundaries (educational only — no personal dosing advice).
- ward_verdict: 1–2 blunt sentences on what actually changes on a ward round in Kisumu/Kenya right now.
- what_to_watch: 1 sentence on guideline/approval/follow-up milestone.
- pull_line: 1 sharp analytical sentence (no fabricated quotes).

FACTS:
{fact_blocks}
"""
                    groq_desk_prompt = desk_prompt.replace(fact_blocks, groq_blocks)
                    schema_cls = MedicineDeskDraft
                else:
                    desk_prompt = f"""You are the {label} Editor for "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).
VOICE: {voice}
{EDITORIAL_BANS}

Write EXACTLY {len(cls)} stories matching slot 0..{len(cls)-1}.
- Follow each slot's Target Depth strictly. Rich stories get real depth with scene/stakes opening, crossheads (first section crosshead="", later sections 2–4 word crossheads), competing angles when 2+ outlets appear, and concrete facts. Snippet-only stories stay tight (110–180 words) with zero invented details.
- Headline: 2–7 word punchy broadsheet display headline (no bloated SEO headlines).
- pull_line: 1 sharp analytical sentence in the paper's voice (NOT a fabricated quote from a person).
- players_and_stakes: 2–3 crisp bullets ("Entity: what they want or risk") for rich stories, or [] for brief snippets.
- by_the_numbers: verified numbers strictly from Facts (or [] if none).
- what_to_watch: 1 concrete sentence on next milestone or unresolved tension.
- wikimedia_query: 2–4 concrete nouns for photo fallback.

FACTS:
{fact_blocks}
"""
                    groq_desk_prompt = desk_prompt.replace(fact_blocks, groq_blocks)
                    schema_cls = DeskDraft

                try:
                    draft_res, provider = generate_structured(
                        client, desk_prompt, schema_cls, f"Desk: {label}", groq_desk_prompt
                    )
                    print(f"[DESK OK] {label:20s} ({len(draft_res.stories)}/{len(cls)}) via {provider}")
                    ai_ok += 1
                    by_slot = {st.slot: st for st in draft_res.stories}
                    for i, cl in enumerate(cls):
                        st = by_slot.get(i)
                        if st is None and i < len(draft_res.stories):
                            st = draft_res.stories[i]
                        if st is not None:
                            extra = None
                            if key == "medicine":
                                extra = {
                                    "key_facts": [x.strip() for x in st.key_facts if x.strip()],
                                    "caveat_cost_kenya": st.caveat_cost_kenya.strip(),
                                    "caveat_safety": st.caveat_safety.strip(),
                                    "ward_verdict": st.ward_verdict.strip(),
                                }
                            feats.append(hydrate_story(st, cl, enriched, wiki_client, extra))
                        else:
                            feats.append(
                                make_fallback_story(
                                    cl, enriched, wiki_client, label, is_med=(key == "medicine")
                                )
                            )
                except Exception as exc:
                    print(f"[DESK FALLBACK] {label}: {exc}")
                    for cl in cls:
                        feats.append(
                            make_fallback_story(
                                cl, enriched, wiki_client, label, is_med=(key == "medicine")
                            )
                        )

            for f in feats:
                desk_headlines_summary.append(f"{label}: {f['headline']} ({f['subhead'][:90]})")

            wire_cands = [
                c for c in candidates if c["section_hint"] == key and c["id"] not in featured_ids
            ][:MAX_WIRE_PER_DESK]
            wire_items = [build_wire_item(c, key) for c in wire_cands]

            total_features += len(feats)
            total_wire += len(wire_items)
            desks_out[key] = {
                "key": key,
                "label": label,
                "subtitle": subtitle,
                "featured": feats,
                "wire": wire_items,
            }

    # --- 3. Kiswahili (Taifa Leo), Banter, Quiz & Audio Wrap ---
    swahili_cands = [c for c in candidates if c["section_hint"] == "kiswahili"][:8]
    fun_cands = [c for c in candidates if c["section_hint"] == "fun"]
    comic_cand = next((c for c in fun_cands if c["beat_hint"] == "xkcd"), None)
    banter_cand = next((c for c in fun_cands if c["beat_hint"] != "xkcd"), None)
    fun_wire = [
        build_wire_item(c, "fun")
        for c in fun_cands
        if c is not comic_cand and c is not banter_cand
    ][:14]
    total_wire += len(fun_wire)

    swahili_ctx = "\n".join(f"- {c['title']} ({c['source_name']})" for c in swahili_cands[:5]) or "None"
    banter_ctx = (
        f"{banter_cand['source_name']}: {banter_cand['title']} :: {banter_cand['summary']}"
        if banter_cand
        else "None"
    )
    wrap_prompt = f"""You are wrapping up tonight's 16-desk edition of "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).
{EDITORIAL_BANS}

TASKS:
- rapid_briefs: 8 crisp 1-sentence factual flashes highlighting major headlines from across Kenya, counties, business, Africa, world, medicine, sports, and culture.
- kiswahili_corner: 2–3 natural Kenyan Kiswahili paragraphs reflecting on tonight's top Kenya headlines (especially Taifa Leo items below) + 1 authentic short Dholuo greeting/proverb in dholuo_note.
- meme_title & meme_explainer: 2–3 plain-English sentences unpacking tonight's banter item ({banter_ctx}).
- quiz: EXACTLY 10 multiple-choice questions (4 options each, 0-based answer_index, 1-sentence explanation) spread across Kenya/politics, counties/business, Africa/world, medicine, KE sports, global sports (F1/NBA/football), tech, history, film/music, and style/books.
- audio_script: 280–340 words in a sharp Kenyan evening newsreader voice covering the cover story, counties/business, world, medicine caveat, Kenya + global sports, and signing off warmly for Kisumu suppertime.

TAIFA LEO HEADLINES:
{swahili_ctx}

TONIGHT'S EDITION HEADLINES:
{chr(10).join(desk_headlines_summary[:45])}
"""
    wrap_res = None
    try:
        time.sleep(GEMINI_PACING_SECONDS)
        wrap_res, provider = generate_structured(client, wrap_prompt, WrapDraft, "Wrap & Quiz")
        print(f"[WRAP OK] via {provider}")
        ai_ok += 1
    except Exception as exc:
        print(f"[WRAP FALLBACK] {exc}")

    if not editors_note:
        editors_note = (
            f"Tonight's expanded 16-desk edition carries {total_features} broadsheet stories "
            f"and {total_wire} wire dispatches across Kenya, all 47 counties, business, world, "
            "medicine, sports, history, tech, and culture — finite, chronological, zero algorithms."
        )

    swahili_corner = (
        wrap_res.kiswahili_corner.model_dump()
        if wrap_res
        else {
            "title": "Habari za Jioni kutoka Taifa Leo",
            "paragraphs": [
                "Madawati yote 16 ya leo yamekamilika pamoja na viungo vya moja kwa moja vya Taifa Leo hapa chini.",
                "Soma habari kamili kwa utulivu kabla ya kupumzika usiku huu.",
            ],
            "dholuo_note": "Oimore kod habari mag odhiambo — som adimba to iywe maber.",
        }
    )
    swahili_corner["links"] = [
        {
            "title": c["title"],
            "url": c["url"],
            "source_name": c["source_name"],
            "published": c["published"],
        }
        for c in swahili_cands
    ]

    rapid_briefs = (
        wrap_res.rapid_briefs
        if wrap_res
        else [line.split(": ", 1)[-1] for line in desk_headlines_summary[:8]]
    )
    meme_title = (
        wrap_res.meme_title
        if wrap_res
        else (banter_cand["title"] if banter_cand else "Tonight's Banter Pick")
    )
    meme_explainer = (
        wrap_res.meme_explainer
        if wrap_res
        else (banter_cand["summary"] if banter_cand and banter_cand["summary"] else "Open the link below for tonight's banter item.")
    )
    quiz_items = [q.model_dump() for q in wrap_res.quiz] if wrap_res else []
    audio_script = (
        wrap_res.audio_script
        if wrap_res
        else (
            f"Good evening from The Nyalenda Edition. Tonight's cover story is {lead_story['headline']}. "
            f"All 16 desks carry {total_features} stories and {total_wire} wire dispatches. Rest well."
        )
    )

    edition = {
        "schema_version": 4,
        "meta": {
            "publication": "The Nyalenda Edition",
            "date": edition_date,
            "day_label": now_eat.strftime("%A, %d %B %Y"),
            "generated_at_eat": now_eat.strftime("%H:%M EAT"),
            "front_headline": front_headline,
            "editors_note": editors_note,
            "issue_number": max(1, (now_eat.date() - datetime(2026, 12, 21).date()).days + 1),
            "total_features": total_features,
            "total_wire": total_wire,
            "desk_count": len(DESKS),
            "ai_calls_ok": f"{ai_ok}/{total_calls}",
        },
        "lead": lead_story,
        "rapid_briefs": rapid_briefs,
        "kiswahili_corner": swahili_corner,
        "desks": desks_out,
        "fun_wire": fun_wire,
        "back_page": {
            "meme_title": meme_title,
            "meme_explainer": meme_explainer,
            "banter_link": {
                "title": banter_cand["title"],
                "url": banter_cand["url"],
                "source_name": banter_cand["source_name"],
                "image_url": banter_cand["image_url"],
            }
            if banter_cand
            else None,
            "comic": {
                "title": comic_cand["title"],
                "url": comic_cand["url"],
                "image_url": comic_cand["image_url"],
                "source_name": comic_cand["source_name"],
            }
            if comic_cand
            else None,
            "quiz": quiz_items,
        },
        "audio_script": audio_script,
    }

    write_edition(edition, edition_date, ai_ok, total_calls)


if __name__ == "__main__":
    main()