import calendar
import html
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import feedparser
import httpx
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
KEEP_DAYS = 14
PRIMARY_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACK_MODEL = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

REPO_URL = "https://github.com/ozablon61-cpu/nyalenda-edition"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
WIKIMEDIA_UA = f"NyalendaEdition/1.0 ({REPO_URL}; personal-noncommercial-reader)"


# --- Pydantic Schema (strict, flat, API-safe) ---
class StoryPick(BaseModel):
    article_id: int
    headline: str
    summary: str
    tag: str
    wikimedia_query: str


class LeadPick(BaseModel):
    article_id: int
    headline: str
    summary: str
    why_it_matters: str
    tag: str
    wikimedia_query: str


class MedicinePick(BaseModel):
    article_id: int
    headline: str
    summary: str
    caveat_cost_kenya: str
    caveat_safety: str
    wikimedia_query: str


class KiswahiliCorner(BaseModel):
    title: str
    body: str
    dholuo_note: str


class MemeBrief(BaseModel):
    title: str
    explainer: str
    banter_article_id: int


class QuizItem(BaseModel):
    question: str
    options: list[str]
    answer_index: int
    explanation: str


class AIEditionPlan(BaseModel):
    front_headline: str
    editors_note: str
    lead: LeadPick
    kenya_local: list[StoryPick]
    africa_world: list[StoryPick]
    pullout_intro: str
    pullout_items: list[StoryPick]
    medicine: list[MedicinePick]
    kiswahili_corner: KiswahiliCorner
    meme_brief: MemeBrief
    comic_article_id: int
    quiz: list[QuizItem]
    audio_script: str


# --- Helpers ---
def clean_text(raw: str, max_len: int = 340) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(html.unescape(raw), "html.parser")
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return text


def norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())[:65]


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
        if url.startswith("http") and ("image" in mime or re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I)):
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


def fetch_feeds(config: dict[str, Any], now_eat: datetime) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    weekday = now_eat.strftime("%A")
    pullout_cfg = config["pullouts"][weekday]

    feed_groups: list[tuple[str, list[dict[str, Any]]]] = [
        ("pullout", pullout_cfg["feeds"]),
    ]
    for sec, feeds in config["sections"].items():
        feed_groups.append((sec, feeds))

    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    candidates: list[dict[str, Any]] = []
    now_utc = datetime.now(timezone.utc)

    with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as client:
        for section, feeds in feed_groups:
            for spec in feeds:
                name = spec["name"]
                url = spec["url"]
                max_items = spec.get("max_items", 5)
                max_age = spec.get("max_age_hours", 96)
                try:
                    resp = client.get(url)
                    resp.raise_for_status()
                    parsed = feedparser.parse(resp.text)
                except Exception as exc:
                    print(f"[SKIP] {name}: {exc}")
                    continue

                added = 0
                for entry in parsed.entries:
                    if added >= max_items:
                        break
                    link = (getattr(entry, "link", "") or "").strip()
                    title = clean_text(getattr(entry, "title", ""), 180)
                    if not link or not title:
                        continue

                    dt = parse_entry_dt(entry)
                    if dt and (now_utc - dt) > timedelta(hours=max_age):
                        continue

                    tkey = norm_key(title)
                    if link in seen_urls or tkey in seen_titles:
                        continue

                    summary_raw = getattr(entry, "summary", "") or getattr(entry, "description", "")
                    img_url = extract_rss_image(entry)
                    seen_urls.add(link)
                    seen_titles.add(tkey)

                    candidates.append({
                        "id": len(candidates),
                        "section_hint": section,
                        "source_name": name,
                        "feed_type": spec.get("type", "rss"),
                        "title": title,
                        "url": link,
                        "summary": clean_text(summary_raw, 340),
                        "published": dt.astimezone(EAT).strftime("%d %b %Y, %H:%M EAT") if dt else now_eat.strftime("%d %b %Y"),
                        "image_url": img_url,
                        "image_credit": name if img_url else "",
                    })
                    added += 1
                print(f"[OK]   {section:12s} | {name:24s} | +{added}")

    return candidates, pullout_cfg


def call_gemini(candidates: list[dict[str, Any]], now_eat: datetime, pullout_cfg: dict[str, Any]) -> AIEditionPlan:
    client = genai.Client()
    slim_lines = [
        f'[{c["id"]}] ({c["section_hint"]} | {c["source_name"]} | {c["published"]}) {c["title"]} :: {c["summary"]}'
        for c in candidates
    ]

    prompt = f"""You are the Managing Editor of "The Nyalenda Edition", an evening Kenyan broadsheet for a 4th-year MBChB medical student in Kisumu, Kenya (rotations at JOOTRH, hates doomscrolling, loves film including Dune, music, tech/React, fashion, photography, literature, wildlife, Kenyan banter, and clinical caveats).

Edition date: {now_eat.strftime('%A, %d %B %Y')} (EAT).
Today's Pullout Special: {pullout_cfg['title']} — {pullout_cfg['subtitle']}.

Rules:
- Select ONLY from the numbered candidate items below using their exact integer article_id. Never invent IDs or news.
- Rewrite headlines punchily like a print newspaper desk, and keep summaries factual, concise (2-3 sentences), grounded strictly in the provided snippet. Do NOT pad with speculation.
- lead: pick the single strongest story overall (Kenyan national/Kisumu or major global/film/health event). Include a 1-sentence why_it_matters.
- kenya_local: pick 4 distinct items from Kisumu/Kenya feeds (if fewer exist, use the strongest available African/film items).
- africa_world: pick 4 distinct items spanning Africa & World (include 1 film_watch item if strong news exists, e.g., Dune).
- pullout_items: pick 3-4 distinct items matching today's pullout ({pullout_cfg['title']}). Write pullout_intro (2 sentences).
- medicine: pick 2 distinct items from medicine/health feeds. For EVERY medical item:
  - caveat_cost_kenya: pragmatic note on cost, generic availability, and real-world feasibility in a Kenyan Level 4/5 public hospital (be honest, distinguish fact from general resource context without inventing exact prices).
  - caveat_safety: key clinical pitfall, renal/hepatic/monitoring warning, or guideline boundary (never give personalized patient dosing advice).
- kiswahili_corner: 1 crisp 2-3 sentence summary or light evening reflection written in natural Kenyan Kiswahili covering today's top local theme (no filler). Put 1 short Dholuo cultural/proverbial touch or greeting in dholuo_note (empty string if weekday feels too busy; always include on weekends).
- meme_brief: pick 1 item from fun (Nairobi Wire / Know Your Meme / The Onion) as banter_article_id (or -1 if none), and write a 2-sentence plain-English explainer of a trending internet/culture reference or that funny item.
- comic_article_id: exact id of the xkcd item in the list, or -1 if none.
- quiz: exactly 3 multiple-choice questions (4 options each, 0-based answer_index, 1-sentence explanation) strictly testing facts from the stories you picked.
- audio_script: ~160-200 words, lively evening newsreader voice suitable for text-to-speech, reading the top headlines, today's pullout, 1 clinical caveat, and signing off warmly for Kisumu suppertime.
- wikimedia_query: 2-4 clean concrete nouns (e.g., "Kisumu Lake Victoria", "Nairobi skyline", "cinema projector film", "blood pressure cuff") for photo fallback.

CANDIDATE ARTICLES:
{chr(10).join(slim_lines)}
"""

    last_err: Exception | None = None
    for model_id in (PRIMARY_MODEL, PRIMARY_MODEL, FALLBACK_MODEL):
        try:
            print(f"[AI] Calling {model_id} with {len(candidates)} candidates...")
            resp = client.models.generate_content(
                model=model_id,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=AIEditionPlan,
                ),
            )
            return AIEditionPlan.model_validate_json(resp.text)
        except Exception as exc:
            last_err = exc
            print(f"[AI WARN] {model_id} failed: {exc}")
            time.sleep(15)
    raise RuntimeError(f"All Gemini attempts failed: {last_err}")


def decode_if_google_news(url: str, decoded_budget: list[int]) -> str:
    if "news.google.com" not in url or gnewsdecoder is None or decoded_budget[0] <= 0:
        return url
    decoded_budget[0] -= 1
    try:
        res = gnewsdecoder(url, interval=0.5)
        if res.get("success") and res.get("decoded_url"):
            return res["decoded_url"]
    except Exception:
        pass
    return url


def fetch_og_image(client: httpx.Client, url: str) -> str:
    if not url.startswith("http") or "news.google.com" in url:
        return ""
    try:
        resp = client.get(url, timeout=8.0)
        if "text/html" not in resp.headers.get("content-type", "").lower():
            return ""
        soup = BeautifulSoup(resp.text[:120000], "html.parser")
        for prop in ("og:image", "og:image:url", "twitter:image"):
            tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
            if tag and tag.get("content"):
                return urljoin(url, tag["content"].strip())
    except Exception:
        pass
    return ""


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


def hydrate_story(
    pick: Any,
    by_id: dict[int, dict[str, Any]],
    client: httpx.Client,
    decoded_budget: list[int],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    cand = by_id.get(pick.article_id)
    if not cand:
        return None
    real_url = decode_if_google_news(cand["url"], decoded_budget)
    img_url = cand["image_url"]
    img_credit = cand["image_credit"]

    if not img_url:
        og = fetch_og_image(client, real_url)
        if og:
            img_url = og
            img_credit = cand["source_name"]

    if not img_url:
        wiki_url, wiki_credit = fetch_wikimedia_image(client, pick.wikimedia_query)
        if wiki_url:
            img_url = wiki_url
            img_credit = wiki_credit

    item = {
        "id": f"s-{cand['id']}",
        "headline": pick.headline,
        "summary": pick.summary,
        "source_name": cand["source_name"],
        "url": real_url,
        "published": cand["published"],
        "image_url": img_url,
        "image_credit": img_credit,
        "image_alt": pick.headline,
    }
    if extra:
        item.update(extra)
    return item


def write_edition(edition: dict[str, Any], edition_date: str) -> None:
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
            index_items.append({
                "date": data["meta"]["date"],
                "day_label": data["meta"]["day_label"],
                "pullout_title": data["pullout"]["title"],
                "front_headline": data["meta"]["front_headline"],
                "file": f"data/editions/{f.name}",
            })
        except Exception:
            continue
    index_path.write_text(json.dumps(index_items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {edition_path.name}, latest.json, and index.json ({len(index_items)} archived).")


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("ERROR: Set GEMINI_API_KEY in your environment or GitHub Secrets.")

    now_eat = datetime.now(EAT)
    edition_date = now_eat.strftime("%Y-%m-%d")
    config = json.loads(FEEDS_PATH.read_text(encoding="utf-8-sig"))

    candidates, pullout_cfg = fetch_feeds(config, now_eat)
    if len(candidates) < 8:
        raise SystemExit(f"ERROR: Too few RSS candidates fetched ({len(candidates)}).")

    by_id = {c["id"]: c for c in candidates}
    plan = call_gemini(candidates, now_eat, pullout_cfg)

    decoded_budget = [8]
    with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as client:
        lead = hydrate_story(
            plan.lead, by_id, client, decoded_budget,
            {"why_it_matters": plan.lead.why_it_matters, "tag": plan.lead.tag},
        )
        if not lead:
            lead = hydrate_story(
                type("Fallback", (), {"article_id": candidates[0]["id"], "headline": candidates[0]["title"], "summary": candidates[0]["summary"], "wikimedia_query": "Kenya news"})(),
                by_id, client, decoded_budget, {"why_it_matters": "", "tag": "TOP STORY"},
            )

        kenya_local = [s for p in plan.kenya_local if (s := hydrate_story(p, by_id, client, decoded_budget, {"tag": p.tag}))]
        africa_world = [s for p in plan.africa_world if (s := hydrate_story(p, by_id, client, decoded_budget, {"tag": p.tag}))]
        pullout_items = [s for p in plan.pullout_items if (s := hydrate_story(p, by_id, client, decoded_budget, {"tag": p.tag}))]
        medicine = [
            s for p in plan.medicine
            if (s := hydrate_story(p, by_id, client, decoded_budget, {
                "caveat_cost_kenya": p.caveat_cost_kenya,
                "caveat_safety": p.caveat_safety,
            }))
        ]

        banter_cand = by_id.get(plan.meme_brief.banter_article_id)
        comic_cand = by_id.get(plan.comic_article_id)

    edition = {
        "meta": {
            "publication": "The Nyalenda Edition",
            "date": edition_date,
            "day_label": now_eat.strftime("%A, %d %B %Y"),
            "generated_at_eat": now_eat.strftime("%H:%M EAT"),
            "front_headline": plan.front_headline,
            "editors_note": plan.editors_note,
            "issue_number": max(1, (now_eat.date() - datetime(2026, 12, 21).date()).days + 1),
        },
        "lead": lead,
        "kenya_local": kenya_local,
        "kiswahili_corner": plan.kiswahili_corner.model_dump(),
        "africa_world": africa_world,
        "pullout": {
            "title": pullout_cfg["title"],
            "subtitle": pullout_cfg["subtitle"],
            "intro": plan.pullout_intro,
            "items": pullout_items,
        },
        "medicine": medicine,
        "back_page": {
            "meme_title": plan.meme_brief.title,
            "meme_explainer": plan.meme_brief.explainer,
            "banter_link": {
                "title": banter_cand["title"],
                "url": banter_cand["url"],
                "source_name": banter_cand["source_name"],
                "image_url": banter_cand["image_url"],
            } if banter_cand else None,
            "comic": {
                "title": comic_cand["title"],
                "url": comic_cand["url"],
                "image_url": comic_cand["image_url"],
                "source_name": comic_cand["source_name"],
            } if comic_cand else None,
            "quiz": [q.model_dump() for q in plan.quiz],
        },
        "audio_script": plan.audio_script,
    }

    write_edition(edition, edition_date)


if __name__ == "__main__":
    main()