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
KEEP_DAYS = 6  # Today + up to 5 previous days back
MAX_WIRE_PER_DESK = 26

PRIMARY_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACK_MODEL = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

MODEL_POOL: list[str] = []
for _m in [
    PRIMARY_MODEL,
    FALLBACK_MODEL,
    *os.environ.get("GEMINI_EXTRA_FALLBACKS", "").split(","),
]:
    _m = _m.strip()
    if _m and _m not in MODEL_POOL:
        MODEL_POOL.append(_m)

REPO_URL = "https://github.com/ozablon61-cpu/nyalenda-edition"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
WIKIMEDIA_UA = f"NyalendaEdition/3.1 ({REPO_URL}; personal-noncommercial-reader)"

DESKS = [
    ("kenya", "Kisumu & Kenya", "Kisumu/Nyanza, national politics, economy, SHA & opportunities"),
    ("africa_world", "Africa & World", "East Africa, continental analysis & global affairs"),
    ("medicine", "Medicine", "Clinical studies, therapeutics, paeds & Kenyan bedside caveats"),
    ("science_earth", "Science & Earth", "Breakthroughs, space, geography, ecology & wildlife"),
    ("tech_craft", "Tech & Craft", "African tech, AI, web dev, video & graphic production"),
    ("film_tv", "Film & TV", "Global & African cinema, Dune watch, directing & series"),
    ("music", "Music", "Kenya, East Africa, Afrobeats, hip-hop, R&B & global charts"),
    ("style_photo", "Style & Photo", "Fashion, menswear, streetwear, photography & visual arts"),
    ("books_ideas", "Books & Ideas", "Literature, essays, comics, manga, sociology & culture"),
]

DESK_QUOTAS = {
    "kenya": 3,
    "africa_world": 3,
    "medicine": 3,
    "science_earth": 2,
    "tech_craft": 2,
    "film_tv": 2,
    "music": 2,
    "style_photo": 2,
    "books_ideas": 2,
}


# --- Flat Pydantic Schemas ---
class CuratorPlan(BaseModel):
    lead_id: int
    kenya_ids: list[int]
    africa_world_ids: list[int]
    medicine_ids: list[int]
    science_earth_ids: list[int]
    tech_craft_ids: list[int]
    film_tv_ids: list[int]
    music_ids: list[int]
    style_photo_ids: list[int]
    books_ideas_ids: list[int]
    banter_id: int
    comic_id: int


class FullStory(BaseModel):
    article_id: int
    tag: str
    headline: str
    subhead: str
    paragraphs: list[str]
    pull_quote: str
    wikimedia_query: str


class LeadStory(BaseModel):
    article_id: int
    tag: str
    headline: str
    subhead: str
    paragraphs: list[str]
    pull_quote: str
    why_it_matters: str
    key_facts: list[str]
    wikimedia_query: str


class MedicineStory(BaseModel):
    article_id: int
    tag: str
    headline: str
    subhead: str
    paragraphs: list[str]
    key_facts: list[str]
    caveat_cost_kenya: str
    caveat_safety: str
    wikimedia_query: str


class KiswahiliCorner(BaseModel):
    title: str
    paragraphs: list[str]
    dholuo_note: str


class MemeBrief(BaseModel):
    title: str
    explainer: str


class QuizItem(BaseModel):
    question: str
    options: list[str]
    answer_index: int
    explanation: str


class NewsIdeasDraft(BaseModel):
    front_headline: str
    editors_note: str
    lead: LeadStory
    kenya: list[FullStory]
    africa_world: list[FullStory]
    books_ideas: list[FullStory]
    kiswahili_corner: KiswahiliCorner


class MedScienceDraft(BaseModel):
    medicine: list[MedicineStory]
    science_earth: list[FullStory]
    rapid_briefs: list[str]


class CultureTechDraft(BaseModel):
    tech_craft: list[FullStory]
    film_tv: list[FullStory]
    music: list[FullStory]
    style_photo: list[FullStory]
    meme_brief: MemeBrief
    quiz: list[QuizItem]
    audio_script: str


# --- Text & Feed Helpers ---
def clean_text(raw: str, max_len: int = 440) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(html.unescape(raw), "html.parser")
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return text


def norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())[:68]


def word_count(paragraphs: list[str]) -> int:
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


def fetch_one_feed(
    section: str, spec: dict[str, Any], now_utc: datetime, now_eat: datetime
) -> tuple[str, str, list[dict[str, Any]], str]:
    name = spec["name"]
    url = spec["url"]
    feed_type = spec.get("type", "rss")
    max_items = spec.get("max_items", 6)
    max_age = spec.get("max_age_hours", 120)
    rows: list[dict[str, Any]] = []

    resp = None
    last_err = ""
    for attempt in range(2):
        try:
            with httpx.Client(
                timeout=12.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}
            ) as client:
                r = client.get(url)
                if r.status_code == 429 and attempt == 0:
                    time.sleep(5.0)
                    continue
                r.raise_for_status()
                resp = r
                break
        except Exception as exc:
            last_err = str(exc)
            if attempt == 0 and "429" in last_err:
                time.sleep(5.0)
                continue
            break

    if resp is None:
        return section, name, [], last_err or "request failed"

    parsed = feedparser.parse(resp.text)
    for entry in parsed.entries:
        if len(rows) >= max_items:
            break
        link = (getattr(entry, "link", "") or "").strip()
        title = clean_text(getattr(entry, "title", ""), 200)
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
        snippet = clean_text(summary_raw, 360)
        if feed_type == "google_news":
            if norm_key(snippet)[:35] == norm_key(title)[:35] or len(snippet) < 40:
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
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(fetch_one_feed, sec, spec, now_utc, now_eat) for sec, spec in rss_jobs]
        for fut in as_completed(futs):
            sec, name, rows, err = fut.result()
            if err:
                print(f"[SKIP] {sec:14s} | {name:28s} | {err}")
            else:
                print(f"[OK]   {sec:14s} | {name:28s} | +{len(rows)}")
                raw_rows.extend(rows)

    print(f"[GNEWS] Fetching {len(gnews_jobs)} Google News feeds sequentially (1.2s pacing)...")
    for idx, (sec, spec) in enumerate(gnews_jobs):
        if idx > 0:
            time.sleep(1.2)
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
        candidates.append(r)

    print(f"[RSS] Total unique fresh stories captured: {len(candidates)}")
    return candidates


# --- Resilient Gemini Caller ---
def gemini_json(client: genai.Client, prompt: str, schema: Any, label: str) -> Any:
    last_err: Exception | None = None
    waits = [10, 18, 30, 45, 65, 0]
    for idx, wait_s in enumerate(waits):
        model_id = MODEL_POOL[idx % len(MODEL_POOL)]
        try:
            print(f"[AI] {label} -> {model_id} (attempt {idx + 1}/{len(waits)})")
            resp = client.models.generate_content(
                model=model_id,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            parsed = schema.model_validate_json(resp.text)
            if MODEL_POOL[0] != model_id:
                MODEL_POOL.remove(model_id)
                MODEL_POOL.insert(0, model_id)
            return parsed
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            print(f"[AI WARN] {label} ({model_id}): {msg}")
            if any(tok in msg for tok in ("401", "403", "API_KEY_INVALID", "PERMISSION_DENIED")):
                raise
            if wait_s > 0:
                pause = wait_s + random.uniform(0.0, 4.0)
                print(f"[AI WAIT] Sleeping {pause:.1f}s before retry...")
                time.sleep(pause)
    raise RuntimeError(f"Gemini failed for {label}: {last_err}")


# --- Selective In-Memory Article Enrichment ---
def decode_google_url(url: str) -> str:
    if "news.google.com" not in url or gnewsdecoder is None:
        return url
    try:
        res = gnewsdecoder(url, interval=0.2)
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
                timeout=9.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}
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
                    if extracted and len(extracted.strip()) >= 250:
                        full_text = re.sub(r"\n{3,}", "\n\n", extracted.strip())[:3800]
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
        "image_url": img_url,
        "image_credit": img_credit,
    }


def enrich_candidates(
    selected_ids: set[int], by_id: dict[int, dict[str, Any]]
) -> dict[int, dict[str, Any]]:
    enriched: dict[int, dict[str, Any]] = {}
    targets = [by_id[i] for i in selected_ids if i in by_id]
    print(f"[FETCH] Reading full text in memory for {len(targets)} flagship stories...")
    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = {pool.submit(enrich_one, c): c["id"] for c in targets}
        for fut in as_completed(futs):
            cid = futs[fut]
            try:
                enriched[cid] = fut.result()
            except Exception:
                cand = by_id[cid]
                enriched[cid] = {
                    "id": cid,
                    "real_url": cand["url"],
                    "full_text": "",
                    "has_full_text": False,
                    "image_url": cand["image_url"],
                    "image_credit": cand["image_credit"],
                }
    hits = sum(1 for v in enriched.values() if v["has_full_text"])
    print(f"[FETCH] Full text extracted for {hits}/{len(targets)} articles (RSS snippet fallback on rest).")
    return enriched


def fetch_wikimedia_image(client: httpx.Client, query: str) -> tuple[str, str]:
    clean_q = re.sub(r"[^a-zA-Z0-9\s-]", "", query).strip()
    if not clean_q:
        return "", ""
    try:
        resp = client.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": f"{clean_q} filetype:bitmap",
                "gsrlimit": "4",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": "900",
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


def dedupe_picks(
    ids: list[int],
    limit: int,
    used: set[int],
    by_id: dict[int, dict[str, Any]],
    fallback_hint: str,
) -> list[int]:
    out: list[int] = []
    for i in ids:
        if i in by_id and i not in used and len(out) < limit:
            out.append(i)
            used.add(i)
    if len(out) < limit:
        for cid, cand in by_id.items():
            if len(out) >= limit:
                break
            if cid not in used and cand["section_hint"] == fallback_hint:
                out.append(cid)
                used.add(cid)
    return out


def format_source_block(
    ids: list[int],
    by_id: dict[int, dict[str, Any]],
    enriched: dict[int, dict[str, Any]],
) -> str:
    blocks = []
    for cid in ids:
        c = by_id[cid]
        e = enriched.get(cid, {})
        body = e.get("full_text") or c["summary"] or c["title"]
        mode = (
            "FULL ARTICLE TEXT (in memory only)"
            if e.get("has_full_text")
            else "HEADLINE / SNIPPET ONLY (do NOT invent unstated quotes or numbers)"
        )
        blocks.append(
            f"=== ARTICLE [{cid}] ===\n"
            f"Desk: {c['section_hint']} | Source: {c['source_name']} | Published: {c['published']}\n"
            f"Original Headline: {c['title']}\n"
            f"Material: {mode}\n"
            f"Facts:\n{body}\n"
        )
    return "\n".join(blocks)


def hydrate_feature(
    pick: Any,
    by_id: dict[int, dict[str, Any]],
    enriched: dict[int, dict[str, Any]],
    wiki_client: httpx.Client,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    cand = by_id.get(pick.article_id)
    if not cand:
        return None
    enr = enriched.get(pick.article_id, {})
    img_url = enr.get("image_url") or cand["image_url"]
    img_credit = enr.get("image_credit") or cand["image_credit"]
    if not img_url:
        img_url, img_credit = fetch_wikimedia_image(wiki_client, pick.wikimedia_query)

    paras = [p.strip() for p in pick.paragraphs if p.strip()]
    wc = word_count(paras)
    preview = paras[0] if paras else ""
    if len(preview) > 220:
        preview = preview[:219].rsplit(" ", 1)[0] + "…"

    item = {
        "id": f"f-{cand['id']}",
        "tag": pick.tag,
        "headline": pick.headline,
        "subhead": pick.subhead,
        "summary": preview,
        "paragraphs": paras,
        "word_count": wc,
        "read_time_min": max(1, round(wc / 190)),
        "source_full_text_used": bool(enr.get("has_full_text")),
        "source_name": cand["source_name"],
        "url": enr.get("real_url") or cand["url"],
        "published": cand["published"],
        "image_url": img_url,
        "image_credit": img_credit,
        "image_alt": pick.headline,
    }
    if extra:
        item.update(extra)
    return item


def split_fallback_paragraphs(text: str, max_paras: int = 2) -> list[str]:
    if not text:
        return []
    parts = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    if len(parts) <= 1 and len(text) > 240:
        sents = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
        chunks: list[str] = []
        cur = ""
        for s in sents:
            if len(cur) + len(s) > 260 and cur:
                chunks.append(cur.strip())
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            chunks.append(cur.strip())
        parts = chunks
    clipped = []
    for p in parts[:max_paras]:
        if len(p) > 320:
            p = p[:319].rsplit(" ", 1)[0] + "…"
        clipped.append(p)
    return clipped


def make_fallback_feature(
    cid: int,
    by_id: dict[int, dict[str, Any]],
    enriched: dict[int, dict[str, Any]],
    wiki_client: httpx.Client,
    tag_label: str,
    is_lead: bool = False,
    is_med: bool = False,
) -> dict[str, Any]:
    cand = by_id[cid]
    enr = enriched.get(cid, {})
    raw_body = enr.get("full_text") or cand["summary"] or ""
    paras = split_fallback_paragraphs(raw_body, max_paras=2)
    if not paras:
        paras = [
            f"Published by {cand['source_name']} ({cand['published']}). "
            "Open the original source link below to read the complete report."
        ]

    img_url = enr.get("image_url") or cand["image_url"]
    img_credit = enr.get("image_credit") or cand["image_credit"]
    if not img_url:
        img_url, img_credit = fetch_wikimedia_image(wiki_client, " ".join(cand["title"].split()[:4]))

    wc = word_count(paras)
    preview = paras[0][:219].rsplit(" ", 1)[0] + "…" if len(paras[0]) > 220 else paras[0]
    item: dict[str, Any] = {
        "id": f"f-{cid}",
        "tag": f"{tag_label} · WIRE EXCERPT",
        "headline": cand["title"],
        "subhead": f"From {cand['source_name']} — full AI write-up skipped during a temporary Gemini 503 spike.",
        "summary": preview,
        "paragraphs": paras,
        "word_count": wc,
        "read_time_min": max(1, round(wc / 190)),
        "source_full_text_used": bool(enr.get("has_full_text")),
        "source_name": cand["source_name"],
        "url": enr.get("real_url") or cand["url"],
        "published": cand["published"],
        "image_url": img_url,
        "image_credit": img_credit,
        "image_alt": cand["title"],
        "pull_quote": "",
    }
    if is_lead:
        item["why_it_matters"] = (
            "The AI editorial desk hit temporary Gemini high-demand limits during this run; "
            "open the original report below for full reporting."
        )
        item["key_facts"] = [
            f"Source: {cand['source_name']} ({cand['published']})",
            "All daily wire dispatches below remain complete.",
        ]
    if is_med:
        item["key_facts"] = [f"Reported by {cand['source_name']} ({cand['published']})."]
        item["caveat_cost_kenya"] = (
            "Automated Kenya cost/SHA note paused during a temporary Gemini 503 spike. "
            "Confirm availability and coverage against current Kenyan Ministry of Health guidelines and your hospital formulary."
        )
        item["caveat_safety"] = (
            "Always read the full primary study or guideline before applying any finding clinically; "
            "do not rely on a short excerpt for diagnosis or dosing."
        )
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


def write_edition(edition: dict[str, Any], edition_date: str, ai_passes_ok: int) -> None:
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
                    "pullout_title": (data.get("pullout") or {}).get("title", "Complete Edition"),
                    "file": f"data/editions/{f.name}",
                }
            )
        except Exception:
            continue
    index_path.write_text(json.dumps(index_items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[DONE] Saved {edition_path.name} "
        f"({edition['meta']['total_features']} features, {edition['meta']['total_wire']} wire items, "
        f"{ai_passes_ok}/4 AI passes OK, {len(index_items)} kept)."
    )


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("ERROR: Set GEMINI_API_KEY in your environment or GitHub Secrets.")

    now_eat = datetime.now(EAT)
    edition_date = now_eat.strftime("%Y-%m-%d")
    config = json.loads(FEEDS_PATH.read_text(encoding="utf-8-sig"))

    candidates = fetch_all_feeds(config, now_eat)
    if len(candidates) < 20:
        raise SystemExit(f"ERROR: Too few RSS candidates fetched ({len(candidates)}).")

    by_id = {c["id"]: c for c in candidates}
    client = genai.Client()
    ai_passes_ok = 0

    # --- Pass 1: Chief Editor Curator across ALL 9 desks ---
    slim_lines = [
        f'[{c["id"]}] ({c["section_hint"]} | {c["beat_hint"]} | {c["source_name"]}) {c["title"]}'
        for c in candidates
    ]
    curator_prompt = f"""You are the Chief Editor of "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT) — the sole daily news & culture source for a curious 4th-year MBChB medical student in Kisumu, Kenya (JOOTRH rotations; zero social media).

Pick DISTINCT integer article_id values strictly from the candidates below (do NOT repeat any ID across desks):
- lead_id: 1 strongest overall headline (major Kenya/Kisumu, Africa/world, health, or landmark culture event).
- kenya_ids: 3 distinct items from section kenya (try to include Kisumu/Nyanza or politics/economy or opportunities).
- africa_world_ids: 3 distinct items from africa_world.
- medicine_ids: 3 distinct items from medicine (high-value clinical/therapeutics/health news).
- science_earth_ids: 2 distinct items from science_earth (1 science/discovery + 1 wildlife/geography if available).
- tech_craft_ids: 2 distinct items from tech_craft (1 tech/AI/code + 1 video/graphic production if available).
- film_tv_ids: 2 distinct items from film_tv (include Dune/African cinema if present).
- music_ids: 2 distinct items from music (mix Kenya/Africa/hip-hop/R&B/global).
- style_photo_ids: 2 distinct items from style_photo (1 fashion + 1 photography/art if available).
- books_ideas_ids: 2 distinct items from books_ideas (1 literature/comics + 1 sociology/ideas if available).
- banter_id: 1 fun item from fun (Nairobi Wire / Know Your Meme / The Onion), or -1 if none.
- comic_id: exact xkcd id from fun, or -1 if none.

CANDIDATES:
{chr(10).join(slim_lines)}
"""
    curated: CuratorPlan | None = None
    try:
        curated = gemini_json(client, curator_prompt, CuratorPlan, "Curator Pass")
        ai_passes_ok += 1
    except Exception as exc:
        print(f"[AI FALLBACK] Curator Pass failed — picking newest items per desk: {exc}")

    used: set[int] = set()
    if curated and curated.lead_id in by_id:
        lead_id = curated.lead_id
    else:
        lead_id = candidates[0]["id"]
    used.add(lead_id)

    picks = {
        key: dedupe_picks(
            getattr(curated, f"{key}_ids", []) if curated else [],
            limit,
            used,
            by_id,
            key,
        )
        for key, limit in DESK_QUOTAS.items()
    }

    if curated and curated.banter_id in by_id:
        banter_id = curated.banter_id
    else:
        banter_id = next(
            (c["id"] for c in candidates if c["section_hint"] == "fun" and c["beat_hint"] != "xkcd"),
            -1,
        )

    if curated and curated.comic_id in by_id:
        comic_id = curated.comic_id
    else:
        comic_id = next(
            (c["id"] for c in candidates if c["section_hint"] == "fun" and c["beat_hint"] == "xkcd"),
            -1,
        )

    featured_ids = {lead_id}
    for lst in picks.values():
        featured_ids.update(lst)

    # --- Pass 2: In-Memory Full-Text Read for ONLY the 22 Flagship Stories ---
    enriched = enrich_candidates(featured_ids, by_id)

    # --- Pass 3A: News, Politics & Ideas Writer ---
    news_ids = [lead_id] + picks["kenya"] + picks["africa_world"] + picks["books_ideas"]
    news_prompt = f"""You are a senior broadsheet journalist writing "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).

RULES:
- Write ORIGINAL, lively, multi-paragraph newspaper articles in your own words — never copy source sentences verbatim and never write thin 2-line blurbs.
- Ground every name, figure, place, and claim strictly in the provided Facts. When only headline/snippet exists, write 2–3 crisp contextualized paragraphs without fabricating quotes or statistics.
- lead (article_id={lead_id}): 4–5 paragraphs (~350–450 words), headline, subhead, pull_quote, 1-sentence why_it_matters, 3 key_facts bullets.
- kenya (exact IDs {picks['kenya']}): 3 stories, 3 paragraphs each (~220–290 words), headline, subhead, pull_quote.
- africa_world (exact IDs {picks['africa_world']}): 3 stories, 3 paragraphs each (~220–290 words), headline, subhead, pull_quote.
- books_ideas (exact IDs {picks['books_ideas']}): 2 stories, 3 paragraphs each (~200–270 words), headline, subhead, pull_quote.
- kiswahili_corner: 2 crisp Kenyan Kiswahili paragraphs reflecting on today's local theme + 1 short authentic Dholuo greeting or proverb in dholuo_note.
- editors_note: 2–3 warm, grounded sentences welcoming the reader to tonight's full 9-desk edition.
- wikimedia_query: 2–4 clean concrete nouns for photo fallback.

FACTS:
{format_source_block(news_ids, by_id, enriched)}
"""
    news_draft: NewsIdeasDraft | None = None
    try:
        time.sleep(10)
        news_draft = gemini_json(client, news_prompt, NewsIdeasDraft, "News & Ideas Desk")
        ai_passes_ok += 1
    except Exception as exc:
        print(f"[AI FALLBACK] News & Ideas Desk failed — using wire excerpts: {exc}")

    # --- Pass 3B: Medicine, Science & Earth Writer ---
    med_ids = picks["medicine"] + picks["science_earth"]
    med_prompt = f"""You are the Medicine, Science & Environment Editor of "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).

RULES:
- Write ORIGINAL multi-paragraph reporting grounded strictly in the Facts (never copy verbatim, never invent trial figures or quotes).
- medicine (exact IDs {picks['medicine']}): 3 clinical stories, 3–4 paragraphs each (~240–320 words), plus:
  - key_facts: 3 concise evidence bullets.
  - caveat_cost_kenya: 2–4 practical sentences on cost, generic availability, SHA/SHIF context, and real-world feasibility in a Kenyan Level 4/5 public hospital (never invent exact prices).
  - caveat_safety: 2–4 practical sentences on diagnostic/therapeutic pitfalls, monitoring, or guideline boundaries (educational only — never personal dosing advice).
- science_earth (exact IDs {picks['science_earth']}): 2 stories, 3 paragraphs each (~200–270 words), headline, subhead, pull_quote.
- rapid_briefs: 5 crisp 1-sentence news flashes highlighting important factual headlines from tonight's edition.
- wikimedia_query: 2–4 clean concrete nouns for photo fallback.

FACTS:
{format_source_block(med_ids, by_id, enriched)}
"""
    med_draft: MedScienceDraft | None = None
    try:
        time.sleep(10)
        med_draft = gemini_json(client, med_prompt, MedScienceDraft, "Medicine & Science Desk")
        ai_passes_ok += 1
    except Exception as exc:
        print(f"[AI FALLBACK] Medicine & Science Desk failed — using wire excerpts: {exc}")

    # --- Pass 3C: Tech, Film, Music, Style & Back Page Writer ---
    cult_ids = picks["tech_craft"] + picks["film_tv"] + picks["music"] + picks["style_photo"]
    banter_cand = by_id.get(banter_id)
    banter_ctx = (
        f"[{banter_cand['id']}] {banter_cand['source_name']}: {banter_cand['title']} :: {banter_cand['summary']}"
        if banter_cand
        else "None"
    )
    lead_hl_for_prompt = news_draft.lead.headline if news_draft else by_id[lead_id]["title"]

    cult_prompt = f"""You are the Culture, Tech, Film, Music & Style Editor of "The Nyalenda Edition" ({now_eat.strftime('%A, %d %B %Y')}, EAT).

RULES:
- Write ORIGINAL, sharp, multi-paragraph broadsheet journalism grounded strictly in the Facts (no verbatim copying, no invented quotes).
- tech_craft (exact IDs {picks['tech_craft']}): 2 stories, 3 paragraphs each (~200–270 words), headline, subhead, pull_quote.
- film_tv (exact IDs {picks['film_tv']}): 2 stories, 3 paragraphs each (~200–270 words), headline, subhead, pull_quote.
- music (exact IDs {picks['music']}): 2 stories, 3 paragraphs each (~200–270 words), headline, subhead, pull_quote.
- style_photo (exact IDs {picks['style_photo']}): 2 stories, 3 paragraphs each (~200–270 words), headline, subhead, pull_quote.
- meme_brief: 1 crisp title + 2–3 sentence plain-English explainer of tonight's banter item ({banter_ctx}).
- quiz: exactly 6 multiple-choice questions (4 options each, 0-based answer_index, 1-sentence explanation) covering medicine, science, tech, film, music, and style/culture from the stories above.
- audio_script: ~240–280 words, crisp Kenyan evening newsreader voice covering lead ({lead_hl_for_prompt}), top highlights across desks, one clinical caveat, and signing off warmly for Kisumu suppertime.
- wikimedia_query: 2–4 clean concrete nouns for photo fallback.

FACTS:
{format_source_block(cult_ids, by_id, enriched)}
"""
    cult_draft: CultureTechDraft | None = None
    try:
        time.sleep(10)
        cult_draft = gemini_json(client, cult_prompt, CultureTechDraft, "Culture, Tech & Style Desk")
        ai_passes_ok += 1
    except Exception as exc:
        print(f"[AI FALLBACK] Culture, Tech & Style Desk failed — using wire excerpts: {exc}")

    # --- Hydrate Flagship Features (with clean fallback for any missing desk or ID) ---
    draft_lists: dict[str, list[Any]] = {
        "kenya": news_draft.kenya if news_draft else [],
        "africa_world": news_draft.africa_world if news_draft else [],
        "medicine": med_draft.medicine if med_draft else [],
        "science_earth": med_draft.science_earth if med_draft else [],
        "tech_craft": cult_draft.tech_craft if cult_draft else [],
        "film_tv": cult_draft.film_tv if cult_draft else [],
        "music": cult_draft.music if cult_draft else [],
        "style_photo": cult_draft.style_photo if cult_draft else [],
        "books_ideas": news_draft.books_ideas if news_draft else [],
    }

    desks_out: dict[str, Any] = {}
    total_features = 0
    total_wire = 0

    with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as wiki_client:
        if news_draft:
            lead = hydrate_feature(
                news_draft.lead,
                by_id,
                enriched,
                wiki_client,
                {
                    "pull_quote": news_draft.lead.pull_quote,
                    "why_it_matters": news_draft.lead.why_it_matters,
                    "key_facts": news_draft.lead.key_facts,
                },
            )
        else:
            lead = None
        if not lead:
            lead = make_fallback_feature(
                lead_id, by_id, enriched, wiki_client, "Lead", is_lead=True
            )
        total_features += 1

        for key, label, subtitle in DESKS:
            feats: list[dict[str, Any]] = []
            hydrated_ids: set[int] = set()
            for p in draft_lists.get(key, []):
                if p.article_id in hydrated_ids:
                    continue
                if key == "medicine":
                    extra = {
                        "key_facts": p.key_facts,
                        "caveat_cost_kenya": p.caveat_cost_kenya,
                        "caveat_safety": p.caveat_safety,
                    }
                else:
                    extra = {"pull_quote": getattr(p, "pull_quote", "")}
                h = hydrate_feature(p, by_id, enriched, wiki_client, extra)
                if h:
                    feats.append(h)
                    hydrated_ids.add(p.article_id)

            for cid in picks[key]:
                if cid not in hydrated_ids and len(feats) < DESK_QUOTAS[key]:
                    feats.append(
                        make_fallback_feature(
                            cid,
                            by_id,
                            enriched,
                            wiki_client,
                            label,
                            is_med=(key == "medicine"),
                        )
                    )
                    hydrated_ids.add(cid)

            wire_cands = [
                c
                for c in candidates
                if c["section_hint"] == key and c["id"] not in featured_ids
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

    comic_cand = by_id.get(comic_id)
    fun_wire = [
        build_wire_item(c, "fun")
        for c in candidates
        if c["section_hint"] == "fun" and c["id"] not in {banter_id, comic_id}
    ][:12]
    total_wire += len(fun_wire)

    front_headline = news_draft.front_headline if news_draft else lead["headline"]
    editors_note = (
        news_draft.editors_note
        if news_draft
        else (
            f"All 9 desks and {total_wire} fresh wire dispatches landed tonight. "
            "Gemini hit temporary high-demand (503) limits on the News & Ideas pass, "
            "so affected feature cards show short source excerpts with original links."
        )
    )
    kiswahili_corner = (
        news_draft.kiswahili_corner.model_dump()
        if news_draft
        else {
            "title": "Habari za Jioni",
            "paragraphs": [
                "Habari zote za leo zimekusanywa kwenye madawati yote tisa pamoja na orodha kamili ya viungo.",
                "Sehemu ya uandishi wa AI imepata msongamano wa muda mfupi (503), lakini unaweza kusoma habari kamili moja kwa moja kupitia viungo vilivyo chini.",
            ],
            "dholuo_note": "Oimore kod habari mag odhiambo — som adimba to iywe maber.",
        }
    )
    rapid_briefs = (
        med_draft.rapid_briefs
        if med_draft
        else [
            by_id[i]["title"]
            for i in [lead_id, *picks["kenya"][:2], *picks["medicine"][:2]]
            if i in by_id
        ]
    )
    meme_title = (
        cult_draft.meme_brief.title
        if cult_draft
        else (banter_cand["title"] if banter_cand else "Tonight's Banter Pick")
    )
    meme_explainer = (
        cult_draft.meme_brief.explainer
        if cult_draft
        else (
            banter_cand["summary"]
            if banter_cand and banter_cand["summary"]
            else "Open the link below for tonight's banter item."
        )
    )
    quiz_items = [q.model_dump() for q in cult_draft.quiz] if cult_draft else []
    audio_script = (
        cult_draft.audio_script
        if cult_draft
        else (
            f"Good evening from The Nyalenda Edition. Tonight's top headline is: {lead['headline']}. "
            f"You have {total_features} feature stories and {total_wire} wire dispatches across all nine desks. "
            "Have a good evening and rest well."
        )
    )

    edition = {
        "schema_version": 3,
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
        },
        "lead": lead,
        "rapid_briefs": rapid_briefs,
        "kiswahili_corner": kiswahili_corner,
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

    write_edition(edition, edition_date, ai_passes_ok)


if __name__ == "__main__":
    main()