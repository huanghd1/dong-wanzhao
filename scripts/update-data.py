#!/usr/bin/env python3
"""
Autonomous Dual-Track Daily Updater for 东东设计万物 (15 works/day, strict 1 anim + 5 work photos).

Restored Real-AI-First Architecture (V3.5 HD):
  - Track A — 13 Cutting-Edge AI Works / day (Claude-leaning ~70% + Other Top Models ~30%,
              Game-heavy ~6 games + 3 web + 2 app + 1 design + 1 product):
      * Source 1: Awesome Fable 5.2 Showcase (Claude Fable 5.2) — fetches full 1080p MP4
                  from skillry.dev (video.*.w1920.mp4 / video.*.mp4) when available,
                  with seamless animated WebP fallback!
      * Source 2: VibeFather Live Templates (vibefather.ai/templates pages 1-4) +
                  awesome-vibe-coding-websites README — real AI-built games, 3D apps,
                  interactive tools & websites by Claude / Gemini / GPT / DeepSeek / Kimi,
                  decoded from 1440x900 HD MP4 (with multi-frame WebP fallback).
      * Strict ban on boring generic brochure templates & low-value text/webcam clips.
  - Track B — 2 High-Quality World Design & 3D Works / day:
      * Rotating 2 distinct disciplines/day across 建筑 / 工业设计 / 美术 / 3D 渲染 / 商品 3D 展板.
      * Sources: BlenderArtists Hall-of-Fame (likes >= 150, >= 1000px HD renders),
                 ArchDaily large_jpg (1600px+), Dezeen Architecture & Design (2364px),
                 Colossal Fine Art (1600px), Designboom Design & Art (1200px+).
      * Strictly single-work features (rejects listicles, crafts, floorplan-only sets).

Strict 6-Image Contract (ENFORCED FOR EVERY WORK):
  - Image 1 (-1.webp): 1 smooth animated WebP (n_frames >= 5, <= 650 KB, loop=0)
  - Images 2..6 (-2.jpg .. -6.jpg): 5 distinct high-res reference JPGs strictly from the SAME work.
  Any candidate failing the 6-image or visual quality check is skipped cleanly.

Usage:
  python scripts/update-data.py
  python scripts/update-data.py --ai-quota 13 --design-quota 2
  python scripts/update-data.py --skip-if-today
  python scripts/update-data.py --dry-run
"""
import argparse
import colorsys
import datetime
import gzip
import html
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageFilter, ImageOps, ImageStat

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REFS_DIR = ROOT / "assets" / "refs"
FEED_PATH = DATA_DIR / "daily-feed.json"
SEEN_HISTORY_PATH = DATA_DIR / "seen-history.json"
SEED_DATA_JS = ROOT / "src" / "linear" / "data.js"

DATA_DIR.mkdir(parents=True, exist_ok=True)
REFS_DIR.mkdir(parents=True, exist_ok=True)

UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_BOT = "DongDongDesignVault/2.0 (https://github.com/huanghd1/dong-wanzhao)"
CTX = ssl._create_unverified_context()
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))

# 3D-Front-End & High-Craft Game 13-slot daily plan:
# 5 genuine high-craft games + 3 elite 3D/spatial design + 2 pro 3D/interactive apps + 2 3D products + AT MOST 1 elite 3D web (0 if none meets elite bar!)
AI_CATEGORIES = ("game", "design", "app", "product", "web")
AI_SLOT_CATEGORY_PLAN = (
    "game", "design", "game", "app", "game", "product", "design",
    "game", "app", "design", "product", "web", "game",
)
# Cutting-edge multi-model 13-slot plan:
#   - 6 latest Claude on guaranteed non-web slots (Fable 5.2 / Claude 5.6 / Opus 5.5 / future Claude) -> STRICT >= 6 stunning works
#   - 2 latest DeepSeek (DeepSeek V4.1 Flash 1214 / V4.2 / future DeepSeek) -> 2 stunning works
#   - 5 other frontier leaders (GPT-6.3 Astra / Gemini 4 / MiniMax M4 / GLM-5.4 / Kimi K3.1 / future; includes the optional 1 elite 3D web slot)
AI_SLOT_FAMILY_PLAN = (
    "claude", "claude", "other", "claude", "deepseek", "claude", "other",
    "other", "claude", "deepseek", "claude", "other", "other",
)

DESIGN_CATEGORIES = ("render", "product3d", "architecture", "industrial", "art")

CATEGORY_META = {
    "architecture": "建筑",
    "industrial": "工业设计",
    "art": "美术",
    "render": "3D 渲染",
    "spatial": "空间展陈",
    "product3d": "商品 3D 展板",
    "design": "设计",
    "game": "游戏",
    "web": "网页",
    "product": "产品",
    "app": "App",
}

# Elite 3D / Shader / PBR / Physics / Craft signal (used to gate the single allowed web slot & boost non-plastic stunners)
ELITE_3D_CRAFT_RE = re.compile(
    r"(?:3d|webgl|webgpu|three\.?js|glsl|shader|ray\s*trac|path\s*trac|pbr|blender\s*mcp|blender|"
    r"volumetric|caustic|fluid|cloth|physics|kinematic|robotic|tactical|hud|cockpit|flight|"
    r"open\s+world|driving|racing|shooter|fps|roguelike|dungeon|mech|space|orbital|planet|"
    r"globe|topographic|terrain|configurator|sculpt|claymation|architecture|cathedral|museum|"
    r"synth|audio|fft|sequencer|lighting|lut|grading|pcb|circuit|hinge|(?:game|3d|physics|render|voxel|jet|turbine|steam|rocket)\s+engine|mechanical|"
    r"optics|mirror|rainy|storm|papercraft|origami|diorama|voxel|isometric|procedural|cutaway|turntable|superyacht|naval\s+cad)",
    re.I,
)

# Hard ban on AI video-generation / short film / motion-clip / audiogram / model-vs-model comparison videos
VIDEO_GEN_BAN_RE = re.compile(
    r"(?:short\s+film|full\s+film|entire\s+video|anime\s+short|one\s+shot,\s*no\s+cuts|podcast\s+animations?|"
    r"audiogram|caption\s+studio|kinetic\s+type|kinetic\s+caption|video\s+maker|video\s+generator|text[- ]to[- ]video|"
    r"ai\s+video\s+generat|music\s+video|lyric\s+video|movie\s+trailer|course\s+trailer|launch\s+film|product\s+film|"
    r"promo\s+film|intro\s+video|explainer\s+video|birthday\s+film|\bremotion\b|\bsora\b|\bveo\s*\d|\brunway\s+gen|"
    r"\bkling\b|\bseedance\b|\bpika\s+labs|\bhailuo\b|\bluma\s+dream|\bsuno\b|"
    r"\b(?:kimi|opus|claude|fable|gpt|gemini|deepseek|minimax|glm)\s+vs\.?\s+(?:kimi|opus|claude|fable|gpt|gemini|deepseek|minimax|glm)\b|"
    r"one[- ]?shotted\s+this\s+entire\s+video|generate\s+\d+\s+\w*\s*animations?)",
    re.I,
)

# Strict anti-plastic & anti-generic-web ban: kill brochure sites, booking/shop/blog templates & plastic mini-toys
GENERIC_AI_BAN_RE = re.compile(
    r"(?:^|\b)(?:hospital|clinic|dental|dentist|corporate\s+company|company\s+website|personal\s+blog|"
    r"personal\s+website|personal\s+site|showreel|demo\s+reel|portfolio\s+website|portfolio\s+site|"
    r"campground|rv\s+park|plumbing|plumber|accounting|accountant|law\s+firm|attorney|insurance|"
    r"real\s+estate|logistics|manufacturing\s+company|resume|curriculum\s+vitae|coffee\s+shop|"
    r"bakery|barber|salon|cleaning\s+service|moving\s+company|pet\s+shop|veterinary|kindergarten|"
    r"school\s+website|tourism\s+guide|travel\s+agency|gym\s+website|fitness\s+club|youth\s+sports|"
    r"sports\s+club|brand\s+guidelines|church|charity|auto\s+repair|roofing|landscaping|catering|"
    r"wedding|daycare|tutoring|pelican|bicycle\s+svg|"
    r"winery|vineyard|ski\s+resort|knife\s+forge|kitchen\s+knife|booking\s+page|meeting\s+scheduler|"
    r"scheduler\s+booking|festival\s+page|mascot\s+world|job\s+board|recipe\s+blog|podcast\s+show|"
    r"movie\s+theater|showtimes|ticketing\s+website|reading\s+list|book\s+tracker|tools\s+directory|"
    r"ai\s+directory|newsletter\s+page|event\s+page|restaurant\s+website|hotel\s+website|cafe\s+website|"
    r"fashion\s+store|boutique\s+website|clothing\s+store|furniture\s+store|jewelry\s+store|"
    r"explained\s+in\s+(?:japanese|chinese|spanish|french|german|korean)|"
    r"falling\s+sand|neon\s+3d\s+chess|flappy\s+bird|tic[- ]?tac[- ]?toe|minesweeper|sudoku|wordle|"
    r"memory\s+match|focus\s+timer|habit\s+(?:companion|tracker)|pomodoro|todo\s+app|todo\s+list|"
    r"docs\s+site|word\s+puzzle|music\s+streaming\s+app|kanban\s+(?:project\s+)?board|"
    r"personal\s+budget|budget\s+dashboard|expense\s+tracker|weather\s+forecast\s+app|podcast\s+&\s+audio\s+player|team\s+wiki\s+workspace|"
    r"webhook\s+inspector|replay\s+console|control\s+plane\s+for\s+autonomous|manage\s+agents|help\s+desk\s+ticketing|"
    r"conditional\s+form|b2b\s+interactive\s+proposal|startup\s+financial\s+runway|usage\s+billing|movie\s+rating\s+community|retirement\s+monte\s+carlo|"
    r"local\s+ai\s+app|chat\s+app|chatbot|inference\s+engine\s+for\s+agents|open[- ]?webui|\bollama\b|\bwebui\b|"
    r"calculator\s+app|weather\s+card|clicker\s+game|idle\s+game|logo\s+reveal|lip[- ]?synced|"
    r"music\s+video|software\s+engineering\s+takeover|sticker\s+sign|"
    r"dashboard\s+starter|starter\s+template|boilerplate|pitch\s+deck|business\s+deck|slide\s+deck|"
    r"blog\s+and\s+portfolio|developer\s+portfolio|minimal\s+portfolio|creative\s+portfolio|"
    r"launch\s+video|product\s+video|promo\s+video|motion\s+spot|commercial\s+film|ad\s+film|travel\s+ad|\bad\s+for\b|"
    r"waitlist\s+page|pricing\s+page|coming\s+soon|login\s+page|404\s+page|changelog\s+page|release\s+notes\s+page|status\s+page|about\s+page|contact\s+page|faq\s+page|"
    r"says\s+goodbye\s+to\s+opus|birthday\s+film|egg\s+timer|painting\s+a\s+portrait|toggle\s+switch|houseplant\s+care|watering\s+app|"
    r"mockup\s+studio|color\s+ramp|sleeve\s+label|vinyl\s+record\s+sleeve|pop[- ]?up\s+paper|letterpress\s+card|"
    r"holiday\s+tree|gift\s+atelier|espresso\s+machine\s+atelier|lever\s+espresso|physics\s+ai\s+toolkit|pinneapple|19-shot\s+film|"
    r"cap\s+table|dilution\s+modeler|net\s+worth\s+tracker|personal\s+wealth|academic\s+research\s+paper|"
    r"wardrobe\s+outfit|audiobook\s+chapter|smart\s+home\s+app|serverless\s+edge\s+database|cloud\s+platform|"
    r"lifestyle\s+notes|mobile\s+app\b|tracker\s+app\b|g502\s+hub|logitech\s+g502|drop\s+store|console\s+specimen)(?:\b|$)",
    re.I,
)

# Reject multi-project listicles/roundups/gift guides/book lists/news blurbs/retrospectives/contests in Track B
LISTICLE_RE = re.compile(
    r"(?:^|\b)(?:open\s+call|call\s+for|competition|subscribe|podcast|roundup|weekly\s+roundup|"
    r"gift\s+guide|buying\s+guide|shopping\s+guide|holiday\s+guide|editors['’]?\s*picks|"
    r"must[- ]?read|books?\s+of\s+20\d\d|reading\s+list|niche\s+and\s+notable|best\s+books|"
    r"best\s+(?:[a-z-]+\s+){0,2}of\s+20\d\d|favourite\s+buildings|homelessness|youth\s+centre|charity|exhibition\s+stresses|"
    r"looking\s+back\s+at|\d+\s+years\s+of\b|activism|retrospective|obituary|dies\s+at|passes\s+away|"
    r"star\s+in\s+first\s+major\s+redesign|institutional\s+european|announces\s+plans|wins\s+competition|"
    r"telescope\s+unveils|year\s+in\s+review|highlights\s+from|most\s+popular|curated\s+list|this\s+week|colou?r\s+of\s+the\s+year|"
    r"shortlist|winners|voting|challenge\s*#|contest|quiz|job\s+board|best\s+of|top\s+\d+|selects\s+\d+|weirdest|wildest|"
    r"tells\s+dezeen|tells\s+archdaily|\bceo\b|\binterview\b|speaks\s+to|in\s+conversation\s+with|no\s+end\s+in\s+sight|"
    r"five|six|seven|eight|nine|ten|eleven|twelve|\d+\s+(?:[a-z-]+\s+){0,5}(?:best|new|projects|buildings|houses|"
    r"designs|products|chairs|lamps|gadgets|novelty|ways|things|tips|trends|works|picks|ideas|books))(?:\b|$)",
    re.I,
)

BAD_IMG_RE = re.compile(
    r"(?:avatar|logo|icon|gravatar|150x150|100x100|236x|emoji|pixel|doubleclick|"
    r"spinner|placeholder|badge|banner-ad|advert|sponsor|newsletter|author-|profile-)",
    re.I,
)

PLAN_HINT_RE = re.compile(
    r"(?:plan|section|elevation|diagram|axonometric|blueprint|drawing|floorplan|siteplan|chart|map|detail-drawing)",
    re.I,
)

CRAFT_NOISE_RE = re.compile(
    r"(?:crochet|knit|yarn|embroid|quilt|sewing|plush|cake|pastry|cookie|pasta|food\s+art|novelty|meme|dog\s+house)",
    re.I,
)

_FFMPEG_BIN = None


def get_ffmpeg_bin():
    global _FFMPEG_BIN
    if _FFMPEG_BIN:
        return _FFMPEG_BIN
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        _FFMPEG_BIN = sys_ff
        return _FFMPEG_BIN
    try:
        import imageio_ffmpeg
        _FFMPEG_BIN = imageio_ffmpeg.get_ffmpeg_exe()
        return _FFMPEG_BIN
    except Exception:
        return ""


def now_iso():
    return datetime.datetime.now(TZ_CN).isoformat(timespec="seconds")


def today_compact():
    return datetime.datetime.now(TZ_CN).strftime("%Y%m%d")


def today_dash():
    return datetime.datetime.now(TZ_CN).strftime("%Y-%m-%d")


def fetch_bytes(url, timeout=22, retries=1, ua=UA_BROWSER, max_bytes=42 * 1024 * 1024):
    last_err = None
    for attempt in range(retries + 1):
        try:
            curl_bin = "curl.exe" if os.name == "nt" else "curl"
            cmd = [
                curl_bin, "-sL", "--compressed", "--connect-timeout", "8", "--max-time", str(timeout),
                "--max-filesize", str(max_bytes),
                "-H", f"User-Agent: {ua}",
            ]
            if os.name == "nt":
                cmd.append("--ssl-no-revoke")
            cmd.append(url)
            r = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
            if r.returncode == 0 and r.stdout:
                return r.stdout
            last_err = f"curl rc={r.returncode}"
            if r.returncode == 63:
                break
        except Exception as e:
            last_err = e
        # OpenSSL urllib fallback (especially helpful on Windows when Schannel drops TLS handshake)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
                data = resp.read(max_bytes + 1)
                if len(data) <= max_bytes and data:
                    if resp.headers.get("Content-Encoding") == "gzip" or data[:2] == b"\x1f\x8b":
                        data = gzip.decompress(data)
                    return data
        except Exception as e2:
            last_err = f"{last_err}; urllib={e2}"
        if attempt < retries:
            time.sleep(0.35)
    raise RuntimeError(f"Failed to fetch {url[:85]}: {last_err}")


def fetch_text(url, timeout=16, ua=UA_BROWSER):
    try:
        return fetch_bytes(url, timeout=timeout, retries=1, ua=ua).decode("utf-8", "ignore")
    except Exception as e:
        print(f"[WARN] fetch failed: {url[:75]} -> {e}", file=sys.stderr, flush=True)
        return ""


def fetch_json(url, timeout=16, ua=UA_BOT):
    txt = fetch_text(url, timeout=timeout, ua=ua)
    if not txt.strip():
        return {}
    try:
        return json.loads(txt)
    except Exception as e:
        print(f"[WARN] json parse failed: {url[:75]} -> {e}", file=sys.stderr, flush=True)
        return {}


def load_feed():
    if FEED_PATH.exists():
        try:
            data = json.loads(FEED_PATH.read_text(encoding="utf-8"))
            data.setdefault("schemaVersion", 3)
            return data
        except Exception:
            pass
    return {
        "schemaVersion": 3,
        "schedule": "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup)",
        "dailyQuota": 15,
        "aiQuota": 13,
        "designQuota": 2,
        "imagesPerWork": 6,
        "maxImagesPerWork": 6,
        "lastUpdatedAt": None,
        "lastRunSummary": "每日更新 15 部（顶尖前沿 AI 13 部：偏 Claude 与游戏并兼顾网页/App + 建筑/工业/美术/渲染/3D 精选 2 部，每部 1 动图 + 5 作品图）",
        "categories": list(CATEGORY_META.keys()),
        "items": [],
    }


def save_feed(feed):
    tmp = FEED_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(feed, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(FEED_PATH)


def canonical_url_keys(url):
    raw_l = (url or "").strip().lower()
    m_sv = re.search(r"(https?://[^?#]*skillry\.dev/ai-videos/([^/?#]+))\?[^#]*\bvideo=([a-z0-9_-]+)", raw_l)
    if m_sv:
        return [f"{m_sv.group(1)}?video={m_sv.group(3)}", f"skillry:{m_sv.group(2)}:v{m_sv.group(3)}"]
    u = raw_l.split("?")[0].rstrip("/")
    keys = [u] if u else []
    if "sketchfab.com/" in u:
        m = re.search(r"([0-9a-f]{32})$", u)
        if m:
            keys.append(f"sketchfab:{m.group(1)}")
    if "blenderartists.org/t/" in u:
        m = re.search(r"/t/(?:[^/]+/)?(\d+)", u)
        if m:
            keys.append(f"ba:{m.group(1)}")
    if "vibefather.ai/templates/" in u:
        slug = u.rsplit("/templates/", 1)[-1].strip("/")
        if slug:
            keys.append(f"vf:{slug}")
    m_sk = re.search(r"skillry\.dev/ai-videos/([^/]+)/([^/?#]+)", u)
    if m_sk:
        route, slug = m_sk.group(1).strip("/"), m_sk.group(2).strip("/")
        if slug:
            keys.append(f"skillry:{slug}")
            keys.append(f"skillry:{route}:{slug}")
            if route == "fable5-2":
                keys.append(f"f52:{slug}")
    return keys


def load_seen_history():
    if SEEN_HISTORY_PATH.exists():
        try:
            data = json.loads(SEEN_HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"schemaVersion": 1, "urls": [], "titles": [], "normTitles": []}


def append_seen_history(items):
    if not items:
        return
    ledger = load_seen_history()
    urls_set = set(ledger.get("urls") or [])
    titles_set = set(ledger.get("titles") or [])
    for it in items:
        for k in canonical_url_keys(it.get("sourceUrl")):
            urls_set.add(k)
        if it.get("canonicalId"):
            urls_set.add(str(it["canonicalId"]).strip().lower())
        t = (it.get("title") or "").strip().lower()
        if t:
            titles_set.add(t)
    ledger["schemaVersion"] = 1
    ledger["updatedAt"] = now_iso()
    ledger["urls"] = sorted(urls_set)
    ledger["titles"] = sorted(titles_set)
    tmp = SEEN_HISTORY_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SEEN_HISTORY_PATH)


def existing_urls_and_titles(exclude_date=None):
    seen_urls, seen_titles = set(), set()
    ledger = load_seen_history()
    for u in ledger.get("urls") or []:
        if u:
            seen_urls.add(str(u).lower())
    for t in ledger.get("titles") or []:
        if t:
            seen_titles.add(str(t).strip().lower())
    feed = load_feed()
    for it in feed.get("items", []):
        if exclude_date and it.get("discoveredDate") == exclude_date:
            continue
        for k in canonical_url_keys(it.get("sourceUrl")):
            seen_urls.add(k)
        if it.get("canonicalId"):
            seen_urls.add(it["canonicalId"].lower())
        if it.get("title"):
            seen_titles.add(it["title"].strip().lower())
    if SEED_DATA_JS.exists():
        txt = SEED_DATA_JS.read_text(encoding="utf-8", errors="ignore")
        for u in re.findall(r'sourceUrl:\s*"([^"]+)"', txt):
            for k in canonical_url_keys(u):
                seen_urls.add(k)
        for t in re.findall(r'title:\s*"([^"]+)"', txt):
            seen_titles.add(t.strip().lower())
    return seen_urls, seen_titles


def decode_json_escapes(s):
    return html.unescape(re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s or ""))


def clean_plain_text(raw, limit=220):
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    txt = txt.replace("\xa0", " ")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:limit]


def clean_model_display(raw):
    txt = clean_plain_text(raw, 120)
    txt = re.sub(r"\s*[·|]\s*(Live demo|Prompt|DESIGN\.md).*$", "", txt, flags=re.I)
    txt = txt.strip(" ·,|")
    if len(txt) > 42:
        parts = [p.strip() for p in re.split(r"[,·/|]", txt) if p.strip()]
        txt = " / ".join(parts[:2])[:42]
    return txt


def guess_ai_category(text, section_hint="", type_tags=None):
    """Accurately classify AI works without mistaking launch pages, consoles, or explainers for games."""
    t_tags = {str(x).lower() for x in (type_tags or [])}
    t = f"{text} {section_hint}".lower()

    # Guard FIRST against non-game pages/tools whose title happens to mention "game" (e.g. "Indie Game Launch Page", "API Replay Console")
    if re.search(
        r"\b(?:launch\s+page|landing\s+page|homepage|website|portfolio|boutique|store|shop\s+page|"
        r"product\s+page|configurator|studio\s+website|event\s+page|field\s+guide|travel\s+journal)\b",
        t,
    ):
        return "product" if re.search(r"\b(?:product|shop|store|commerce|gadget|launch|saas|pricing|banner\s+studio)\b", t) else "web"
    if re.search(
        r"\b(?:webhook|inspector|replay\s+console|api\s+|code\s+playground|ide|terminal|cli|dashboard|"
        r"workspace|editor|calculator|calendar|notes|kanban|synthesizer|synth|daw|drum\s+machine|"
        r"telegraph|messenger|whiteboard|music\s+theory|voice\s+notes|meeting\s+summary|explainer|"
        r"visualizer|converter|banner\s+studio|thumbnail|orrery|cymatics|chladni|acoustic\s+plate|"
        r"physics\s+lab|science\s+lab|lighting\s+simulator|wallpaper\s+studio|route\s+planner|"
        r"audio\s+eq|fft\s+spectrum|parametric\s+audio|spectrum\s+analyzer|"
        r"kubernetes|pod\s+scheduling|scheduling\s+simulator|circuit\s+simulator|network\s+simulator)\b",
        t,
    ):
        return "product" if re.search(r"\b(?:saas|voice\s+notes|meeting\s+summary|banner\s+studio|thumbnail|crm|billing)\b", t) else "app"
    if re.search(r"\blab\b", t) and not re.search(r"\b(?:game|shooter|rpg|arcade|puzzle|runner|platformer|racing)\b", t):
        return "design"

    # Respect explicit upstream type facets (e.g., VibeFather facet=type)
    if any(k in t_tags for k in ("browser game", "game", "playable")):
        return "game"
    if any(k in t_tags for k in ("landing page", "landing-page", "portfolio", "editorial")):
        return "web"
    if any(k in t_tags for k in ("e-commerce", "ecommerce", "saas")):
        return "product"
    if any(k in t_tags for k in ("mobile app", "mobile-app")):
        return "app"
    if any(k in t_tags for k in ("interactive explainer", "explainer")):
        return "app"
    if any(k in t_tags for k in ("interactive toy", "toy")):
        return "design"

    if any(k in t for k in (
        "game", "kart", "shooter", "fps", "rpg", "brawler", "minecraft", "voxel",
        "dungeon", "simulator", "arcade", "puzzle", "ski", "flight", "multiplayer",
        "racing", "chess", "playable", "platformer", "battle", "horror", "roblox",
        "tetris", "snake", "breakout", "sandbox", "quest", "delivery", "star destroyer",
        "tower defense", "roguelike", "pinball", "pong", "drift", "racer", "pilot",
        "boss fight", "parkour", "maze", "pac-man", "mario", "zelda", "fortnite",
        "pokemon", "gta", "doom", "quake", "flappy", "runner", "survivor", "arena",
        "game of life"
    )):
        return "game"
    if any(k in t for k in (
        "ios", "android", "macos", "desktop", "mobile app", "electron", "tauri",
        "tracker", "player", "slider", "os ", "app ", "chat app", "mail ",
        "command center", "agent system", "piano", "canvas tool", "utility", "browser"
    )):
        return "app"
    if any(k in t for k in (
        "gallery", "museum", "site", "aquarium", "cathedral", "colosseum", "floor plan",
        "showcase", "festival", "magazine", "architecture", "exhibition",
        "directory", "community", "forum", "globe"
    )):
        return "web"
    if any(k in t for k in (
        "saas", "startup", "platform", "crm", "analytics", "billing", "assistant",
        "agent", "marketplace", "hardware", "watch", "headphones", "device", "commerce",
        "product", "crowdfunding"
    )):
        return "product"
    if "game" in section_hint.lower():
        return "game"
    return "design"


def infer_model_info(model_name, model_family, blob):
    """Future-proof model family & display name inference for current and upcoming AI models."""
    explicit_name = clean_model_display(model_name)
    explicit_family = (model_family or "").strip().lower()
    if not explicit_name:
        patterns = [
            (r"claude\s*(?:opus|sonnet|haiku|fable|mythos)?\s*[0-9]+(?:\.[0-9]+)?(?:\s*[a-z]+)?", None),
            (r"\b(?:opus|sonnet|fable)\s*[0-9]+(?:\.[0-9]+)?", None),
            (r"claude\s*code", "Claude Code"),
            (r"gemini\s*[0-9]+(?:\.[0-9]+)?(?:\s*[a-z]+)?", None),
            (r"gpt-[0-9]+(?:\.[0-9]+)?(?:\s*[a-z]+)?", None),
            (r"\bo[3-9](?:-pro|-mini)?\b", None),
            (r"kimi\s*k[0-9]+(?:\.[0-9]+)?(?:\s*[a-z]+)?", None),
            (r"deepseek\s*[vr]?[0-9]+(?:\.[0-9]+)?(?:\s*flash)?(?:\s*[- ]?1214|\s*[- ]?\d{4})?", None),
            (r"deepseek\s*[- ]?1214", "DeepSeek V4.1 Flash (1214)"),
            (r"glm-[0-9]+(?:\.[0-9]+)?", None),
            (r"grok\s*[0-9]+(?:\.[0-9]+)?", None),
            (r"minimax\s*m[0-9]+(?:\.[0-9]+)?", None),
            (r"qwen\s*[0-9]+(?:\.[0-9]+)?(?:\s*[a-z]+)?", None),
            (r"llama\s*[0-9]+(?:\.[0-9]+)?", None),
        ]
        for pat, fixed in patterns:
            m = re.search(pat, blob, flags=re.I)
            if m:
                explicit_name = fixed or m.group(0).strip()
                break
        if not explicit_name:
            explicit_name = "Claude Series" if explicit_family == "claude" else "Multi-Model AI"

    # Normalize bare "Opus 5.5" / "Sonnet 5.5" / "Fable 5.2" -> "Claude Opus 5.5" etc.
    if re.match(r"^(?:opus|sonnet|haiku|fable|mythos)\b", explicit_name, re.I):
        explicit_name = "Claude " + explicit_name

    if explicit_family not in ("claude", "other"):
        explicit_family = (
            "claude"
            if re.search(r"claude|fable|opus|sonnet|haiku|anthropic", explicit_name + " " + blob, flags=re.I)
            else "other"
        )
    # Tag DeepSeek V4.1 Flash with the 1214 release line when appropriate if bare name matches
    if re.fullmatch(r"deepseek\s*v4\.1\s*flash", explicit_name, re.I):
        explicit_name = "DeepSeek V4.1 Flash (1214)"

    return explicit_family, explicit_name


def model_slot_group(model_name, model_family=""):
    """Internal scheduling bucket: 'claude' (>=6/day), 'deepseek' (2/day), or 'other' (5/day)."""
    nm = (model_name or "").lower()
    if (model_family or "").lower() == "claude" or re.search(r"claude|fable|opus|sonnet|haiku|mythos", nm):
        return "claude"
    if "deepseek" in nm:
        return "deepseek"
    return "other"


def _vendor_family(model_name):
    nm = (model_name or "").lower()
    if re.search(r"claude|fable|opus|sonnet|haiku|mythos|anthropic", nm):
        return "claude"
    if re.search(r"\bgpt\b|astra|\bsol\b", nm):
        return "gpt"
    if "gemini" in nm:
        return "gemini"
    if "deepseek" in nm:
        return "deepseek"
    if "minimax" in nm:
        return "minimax"
    if re.search(r"\bglm\b", nm):
        return "glm"
    if "kimi" in nm:
        return "kimi"
    if "grok" in nm:
        return "grok"
    if "qwen" in nm:
        return "qwen"
    if re.search(r"webgpu|three\.js|webgl", nm):
        return "webgpu3d"
    return ""


def _model_version_tuple(model_name):
    """Extract comparable numeric (major, minor) version tuple from any model name (e.g. Opus 5.6 -> (5, 6), GPT-6.3 -> (6, 3))."""
    nm = (model_name or "").lower()
    m = re.search(r"(?:v|k|m|gpt-?|glm-?|gemini\s*|grok\s*|opus\s*|sonnet\s*|fable\s*|haiku\s*|mythos\s*|claude\s*)(\d+)(?:\.(\d+))?", nm)
    if m:
        return (int(m.group(1)), int(m.group(2) or 0))
    m2 = re.search(r"(\d+)\.(\d+)", nm)
    if m2:
        return (int(m2.group(1)), int(m2.group(2)))
    return (0, 0)


def _norm_model_slug(model_name):
    s = re.sub(r"[^a-z0-9]+", "-", (model_name or "").lower()).strip("-")
    return re.sub(r"-1214$", "", s)


def get_current_live_claude_flagship(live_models=None):
    """Dynamically return the #1 newest live Claude display name (e.g. Claude Fable 5.2 today; Claude Opus 5.6 / Claude 6 automatically when released)."""
    if live_models is None:
        live_models, _ = fetch_vibefather_live_models()
    for _sl, nm, is_c in (live_models or []):
        if is_c:
            return nm
    return "Claude Fable 5.2"


def is_dynamic_claude_flagship(model_name, live_models=None):
    """Return True if model_name is the #1 newest live Claude OR a brand-new unreleased-on-VF Claude leap (e.g. Opus 5.6 / Sonnet 5.6 / Fable 5.3 / Claude 6+)."""
    if _vendor_family(model_name) != "claude":
        return False
    nm = (model_name or "").lower()
    if live_models is None:
        live_models, _ = fetch_vibefather_live_models()
    live_claude = [(sl, name) for sl, name, is_c in (live_models or []) if is_c]
    # Any brand-new Claude version leap (Opus 5.6+, Sonnet 5.6+, Fable 5.3+, Claude 6+) ALWAYS takes supreme flagship!
    ver = _model_version_tuple(nm)
    if re.search(r"(?:claude|opus|sonnet|mythos)\s*(?:5\.[6-9]|[6-9])|fable\s*(?:5\.[3-9]|[6-9])", nm):
        # If live_claude has an even newer version, require matching or beating it
        max_live_ver = max((_model_version_tuple(n) for _, n in live_claude), default=(5, 5))
        if ver >= max_live_ver:
            return True
    if live_claude:
        top_sl, top_nm = live_claude[0]
        slug_norm = _norm_model_slug(nm)
        if slug_norm == top_sl or top_nm.lower() in nm or top_sl in slug_norm:
            return True
        return False
    return bool(re.search(r"fable\s*5\.[2-9]|claude\s*5\.[6-9]|opus\s*5\.[6-9]|claude\s*[6-9]", nm))


def is_obsolete_model(model_name, live_models=None):
    """
    Dynamically reject previous-generation / obsolete models across EVERY vendor family
    (e.g. Claude Opus 5.5 / Sonnet 5.5, GPT-6.2/6.1/6.0, Gemini 4 Argon, old Kimi K3.1, GLM-5.3)
    while automatically welcoming ANY future release (Claude Opus 5.6, Claude 6, GPT-6.4, DeepSeek V4.2+)!
    """
    nm = (model_name or "").lower().strip()
    if not nm:
        return False
    vendor = _vendor_family(nm)
    if not vendor or vendor == "webgpu3d":
        return False

    # Explicit legacy/obsolete signatures from older generations
    if vendor == "gemini" and ("argon" in nm or re.search(r"gemini\s*[123]\b", nm)):
        return True
    if vendor == "kimi" and "k3.1" in nm and "pro" not in nm and not re.search(r"k3\.[2-9]|k[4-9]", nm):
        return True
    if vendor == "gpt" and re.search(r"gpt-?(?:[345]\b|6\s+astra\b|6\.[012]\b)", nm):
        return True
    if vendor == "glm" and re.search(r"glm-?(?:[34]\b|5\.[0-3]\b)", nm):
        return True
    if vendor == "deepseek" and re.search(r"deepseek\s*(?:v[123]\b|r1\b|coder\s*v[12])", nm):
        return True
    if vendor == "claude" and re.search(r"(?:opus|sonnet|haiku)\s*(?:[34]\b|5\.[0-5]\b)|claude\s*(?:[34]\b|5\.[01]\b)", nm):
        return True

    if live_models is None:
        live_models, _ = fetch_vibefather_live_models()
    if not live_models:
        return False

    slug_norm = _norm_model_slug(nm)
    ver = _model_version_tuple(nm)
    fam_entries = [(sl, name) for sl, name, _ in live_models if _vendor_family(name) == vendor]
    if not fam_entries:
        return False

    # If model's version is strictly newer than every live entry in its vendor family (brand-new launch day!), NEVER obsolete!
    max_live_ver = max((_model_version_tuple(n) for _, n in fam_entries), default=(0, 0))
    if ver > max_live_ver:
        return False

    # Keep only the newest live leader(s) per vendor:
    # - gemini keeps top 2 siblings (e.g. Carbon + Neon)
    # - claude keeps top 1 live flagship (or top 2 if #1 is a brand-new post-Fable-5.2 launch like Opus 5.6 so day-1 transition is smooth)
    # - all other vendors keep strictly the #1 newest live generation
    allow_k = 2 if vendor == "gemini" else 1
    if vendor == "claude" and len(fam_entries) >= 2 and "fable-5-2" not in fam_entries[0][0]:
        allow_k = 2
    allowed_slugs = {sl for sl, _ in fam_entries[:allow_k]}
    allowed_names = {name.lower() for _, name in fam_entries[:allow_k]}

    if slug_norm in allowed_slugs or any(an in nm or sl in slug_norm for sl, an in zip(allowed_slugs, allowed_names)):
        return False
    # If this model is explicitly listed in fam_entries AFTER the top allow_k, it is superseded!
    if any(slug_norm == sl or name.lower() in nm for sl, name in fam_entries[allow_k:]):
        return True
    return False


def model_freshness_score(model_name, live_model_ranks=None, posted_at=""):
    """
    Dynamically score models by REAL upstream release order (vibefather.ai/models live rank)
    + semantic version leap detection (so future Claude Opus 5.6 / Claude 6 / GPT-6.4 / DeepSeek V4.2+ auto-lead!)
    + actual work post recency.
    """
    score = 0.0
    nm = (model_name or "").lower()
    slug_norm = _norm_model_slug(nm)
    live_models, ranks_live = fetch_vibefather_live_models()
    ranks = live_model_ranks if live_model_ranks is not None else ranks_live

    # 1. Real live release order from vibefather.ai/models (index 0 = newest released model!)
    if slug_norm in ranks:
        score += max(4.0, 46.0 - ranks[slug_norm] * 2.0)
    else:
        for rk_slug, rk_idx in ranks.items():
            if rk_slug in slug_norm or slug_norm in rk_slug:
                score += max(4.0, 42.0 - rk_idx * 2.0)
                break
        else:
            vendor = _vendor_family(nm)
            if vendor == "claude" and is_dynamic_claude_flagship(model_name, live_models):
                score += 46.0
            elif vendor == "gpt":
                score += 44.0
            elif vendor == "deepseek":
                score += 40.0
            elif vendor in ("minimax", "glm", "gemini", "kimi", "grok"):
                score += 34.0
            else:
                score += 18.0

    # 2. Dynamic flagship & next-gen version leap boost (NEVER hardcoded to Fable 5.2 forever!)
    if _vendor_family(nm) == "claude":
        if re.search(r"(?:claude|opus|sonnet|mythos)\s*(?:5\.[6-9]|[6-9])|fable\s*(?:5\.[3-9]|[6-9])", nm):
            score += 34.0
        elif is_dynamic_claude_flagship(model_name, live_models):
            score += 22.0
    elif re.search(r"gpt-?(?:6\.[4-9]|[7-9])", nm):
        score += 28.0
    elif re.search(r"gpt-?6\.3", nm):
        score += 18.0
    elif re.search(r"deepseek.*(?:v4\.[2-9]|v[5-9]|r[2-9])", nm):
        score += 28.0
    elif re.search(r"deepseek.*(?:1214|v4\.1)", nm):
        score += 18.0

    # 3. Actual post recency (YYYY-MM-DD -> smooth recency bonus so newer showcases auto-lead)
    m_dt = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(posted_at or ""))
    if m_dt:
        y, mo, da = int(m_dt.group(1)), int(m_dt.group(2)), int(m_dt.group(3))
        days = (y - 2026) * 365 + (mo - 1) * 30 + da
        score += max(-10.0, min(60.0, days * 0.08))

    if "multi-model" in nm or "gemini / gpt" in nm:
        score -= 18.0
    return score


def compute_ai_routed_views(cat, model_family):
    views = ["daily"]
    if cat in ("web", "design"):
        views.append("aiweb")
    elif cat == "game":
        views.append("games")
    elif cat in ("product", "app"):
        views.append("products")
    views.append("fable" if model_family == "claude" else "othermodel")
    return views


# ==================== ANTI-RESKIN & SEMANTIC ARCHETYPE DIVERSITY ENGINE ====================
STYLE_NOISE_WORDS = {
    "minimal", "minimalist", "neo", "brutalist", "retro", "vintage", "cyberpunk", "zen",
    "dark", "light", "pastel", "y2k", "swiss", "glass", "glassmorphism", "neon", "kawaii",
    "pixel", "vaporwave", "tactile", "editorial", "holographic", "holo", "modern", "classic",
    "sleek", "playful", "monochrome", "kinetic", "futuristic", "steampunk", "aesthetic",
    "handdrawn", "hand", "drawn", "watercolor", "ink", "paper", "vivid", "colorful", "clean",
    "simple", "stylized", "custom", "interactive", "animated", "animation", "motion", "dynamic",
    "web", "online", "browser", "page", "website", "site", "app", "game", "toy", "tool", "demo",
    "built", "made", "code", "coded", "using", "with", "from", "scratch", "entirely", "style",
    "themed", "inspired", "version", "remake", "remade", "tribute", "one", "shot", "prompt",
    "single", "full", "complete", "project", "template", "starter", "studio", "showcase",
    "gallery", "experience", "the", "and", "for", "that", "this", "into", "over", "above",
    "under", "your", "you", "can", "all", "new", "real", "time", "live", "free", "pro", "ultra",
    "super", "mini", "micro", "tiny", "big", "high", "design", "designs", "designed", "building",
    "world", "3d", "2d", "ai", "claude", "fable", "opus", "sonnet", "gemini", "gpt", "kimi",
    "deepseek", "minimax", "glm", "grok", "awesome", "cool", "epic", "insane", "pretty", "best",
}

ARCHETYPE_RULES = [
    ("portfolio", r"\b(?:portfolio|personal\s+website|personal\s+site|showcase\s+site|showreel|demo\s+reel|bio\s+page)\b"),
    ("resume_cv", r"\b(?:resume|cv|curriculum\s+vitae)\b"),
    ("slide_deck", r"\b(?:deck|keynote|slides?|presentation)\b"),
    ("launch_promo", r"\b(?:launch\s+video|launch\s+film|launch\s+page|product\s+video|motion\s+spot|promo|commercial|trailer|announcement)\b"),
    ("3d_cutaway_mech", r"\b(?:cutaway|jet\s+engine|turbine|espresso\s+machine|camera\s+lens|turbofan|internal\s+combustion)\b"),
    ("3d_interior_arch", r"\b(?:floorplan|kitchen\s+cabinetry|interior\s+studio|villa\s+sun[- ]?path|architectural\s+villa)\b"),
    ("3d_vehicle_naval", r"\b(?:camper\s+van|superyacht|naval\s+cad|electric\s+bike\s+frame|snow\s+train|polar\s+express)\b"),
    ("3d_urban_planner", r"\b(?:urban\s+block\s+planner|isometric\s+urban|cloud\s+architecture\s+studio)\b"),
    ("3d_fashion_sneaker", r"\b(?:sneaker\s+colorway|apparel\s+mockup|shoe\s+config)\b"),
    ("3d_packaging_mockup", r"\b(?:packaging\s+mockup|box\s+packaging|bottle\s+packaging)\b"),
    ("3d_fragrance_scent", r"\b(?:fragrance\s+scent|perfume\s+bottle|bespoke\s+fragrance)\b"),
    ("3d_drone_robotics", r"\b(?:drone\s+swarm|humanoid\s+robotics|robotic\s+arm)\b"),
    ("3d_aquarium_bio", r"\b(?:coral\s+reef|marine\s+ecosystem|flower\s+anatomy|botanical\s+anatomy)\b"),
    ("3d_shader_cad", r"\b(?:shader\s+graph|parametric\s+lamp|parametric\s+2d|technical\s+cad|digital\s+logic\s+circuit)\b"),
    ("science_lab", r"\b(?:orrery|cymatics|chladni|acoustic\s+plate|physics\s+lab|science\s+lab|wave\s+lab|optics\s+lab)\b"),
    ("science_explainer", r"\b(?:explainer|how\s+the\s+[\w\s]+works|water\s+cycle|anatomy|periodic\s+table|why\s+the\s+sky)\b"),
    ("dev_console", r"\b(?:webhook|webhook\s+inspector|http\s+inspector|replay\s+console|api\s+(?:client|tester|debug|console)|http\s+client|sql\s+editor|log\s+viewer)\b"),
    ("shader_wallpaper", r"\b(?:wallpaper|shader\s+art|generative\s+art|screen\s*saver)\b"),
    ("banner_maker", r"\b(?:thumbnail|banner\s+studio|poster\s+maker|og\s+image|social\s+card)\b"),
    ("voice_notes", r"\b(?:voice\s+notes|meeting\s+(?:notes|summary)|transcript|audio\s+notes|dictation)\b"),
    ("kanban_tasks", r"\b(?:kanban|task\s+manager|todo\s+app|issue\s+tracker|linear\s+clone|project\s+board)\b"),
    ("weather_clock", r"\b(?:weather\s+app|forecast|world\s+clock|pomodoro|timer\s+app)\b"),
    ("physics_toy", r"\b(?:physics\s+toy|web\s+toy|squish|hexagon|pendulum|koi\s+pond|fluid\s+sim|particle\s+toy|sand\s+box|fidget|wooden\s+fish|flower\s+garden\s+toy)\b"),
    ("ray_tracer", r"\b(?:ray\s*trac|path\s*trac|bryce|caustic|shader\s+toy)\b"),
    ("voxel_world", r"\b(?:voxel|minecraft|block\s+world|isometric\s+garden|diorama)\b"),
    ("configurator_3d", r"\b(?:configurator|customizer|build\s+your\s+own|car\s+config|shoe\s+config|headphone\s+config|apparel\s+mockup|sneaker\s+colorway)\b"),
    ("music_synth", r"\b(?:synth|synthesizer|keyboard\s+film|drum\s+machine|piano|beat\s+maker|daw|music\s+theory|sound\s+design|sequencer|chord|melody|audio\s+mixer)\b"),
    ("virtual_pet", r"\b(?:virtual\s+pet|pet\s+companion|pet\s+robot|tamagotchi)\b"),
    ("dashboard_saas", r"\b(?:dashboard|analytics|monitor|control\s+panel|command\s+center|saas\s+app|crm|telemetry|energy\s+monitor)\b"),
    ("code_playground", r"\b(?:code\s+playground|code\s+editor|ide|terminal|cli|regex|markdown\s+editor|json\s+viewer)\b"),
    ("ecommerce_shop", r"\b(?:shop|store|boutique|ecommerce|e-commerce|product\s+page|product\s+launch|ceramics|sneaker|watch\s+brand|charging\s+network)\b"),
    ("fps_shooter", r"\b(?:fps|first[- ]?person|shooter|doom|quake|gears\s+of\s+war|fortnite|counter[- ]?strike|gunfight)\b"),
    ("space_flight", r"\b(?:x-wing|star\s+destroyer|star\s+wars|spaceship|space\s+battle|flight\s+sim|dogfight|pilot|rocket|orbital|solar\s+system|galaxy)\b"),
    ("racing_driving", r"\b(?:racing|racer|drift|kart|car\s+game|driving|rally|f1|ski\s+run|bike|motorcycle|hovercar)\b"),
    ("delivery_sim", r"\b(?:delivery|courier|taxi|train\s+sim|bus\s+sim|truck\s+sim|harbor\s+town)\b"),
    ("tower_battle", r"\b(?:battle\s+sim|tower\s+defense|draw\s+battle|arena|brawler|fighting|clash|combat|rts|strategy)\b"),
    ("rpg_dungeon", r"\b(?:dungeon|roguelike|rpg|quest|adventure|zelda|dragon|medieval|castle|ascii\s+dungeon)\b"),
    ("arcade_puzzle", r"\b(?:puzzle|tetris|sudoku|wordle|chess|mahjong|breakout|pinball|pong|snake|pac-man|minesweeper|spend\s+a\s+billion|clicker|idle\s+game)\b"),
    ("platformer_runner", r"\b(?:platformer|runner|parkour|mario|flappy|jump|side[- ]?scroller)\b"),
    ("city_builder", r"\b(?:city\s+builder|town\s+builder|colony\s+builder|village|market|alley|street|metropolis|urban\s+sim|geometry\s+nodes.*street)\b"),
    ("globe_map", r"\b(?:globe|world\s+map|travel\s+journal|flight\s+tracker|route\s+planner|topographic|atlas|cartography|topography)\b"),
    ("drawing_canvas", r"\b(?:drawing|sketch|paint|whiteboard|pixel\s+art|collage|canvas\s+editor|plotter)\b"),
    ("card_deck", r"\b(?:trading\s+card|tarot|poker|solitaire|card\s+game|deck\s+builder|holographic\s+card)\b"),
    ("field_guide", r"\b(?:field\s+guide|encyclopedia|museum|archive|catalog|index|herbarium|taxonomy|butterfly|bird\s+guide)\b"),
    ("morse_hardware", r"\b(?:telegraph|morse|oscilloscope|calculator|clock|watch|walkman|radio|retro\s+os|desktop\s+os|macintosh)\b"),
    ("agency_landing", r"\b(?:landing\s+page|agency|studio\s+site|startup\s+site|brand\s+site)\b"),
    # Track B Design/3D archetypes
    ("arch_house", r"\b(?:house|home|villa|residence|cabin|apartment|pavilion|courtyard)\b"),
    ("arch_public", r"\b(?:museum|library|school|university|theater|stadium|station|tower|commercial\s+building|hotel|gallery)\b"),
    ("render_character", r"\b(?:cat|dog|creature|character|portrait|girl|man|warrior|monster|dragon|animal)\b"),
    ("render_vehicle", r"\b(?:car|porsche|ferrari|bmw|truck|train|aircraft|ship|spaceship|motorcycle|tank)\b"),
    ("product_cnc_robot", r"\b(?:cnc|lathe|milling|robot|mech|arm|machine|engine|turbine)\b"),
]

# Narrow/easily-reskinned archetypes capped to MAX 1 per 7 days; broad genres capped to MAX 2 per 7 days
STRICT_COOLDOWN_ARCHETYPES = {
    "portfolio", "resume_cv", "slide_deck", "launch_promo", "science_lab", "science_explainer",
    "dev_console", "shader_wallpaper", "banner_maker", "voice_notes", "kanban_tasks",
    "weather_clock", "physics_toy", "ray_tracer", "voxel_world", "configurator_3d",
    "music_synth", "virtual_pet", "dashboard_saas", "code_playground", "ecommerce_shop",
    "delivery_sim", "card_deck", "field_guide", "globe_map", "drawing_canvas",
    "morse_hardware", "agency_landing",
}


def classify_archetype(title, desc="", tags=None, cat=""):
    t_low = (title or "").lower()
    for arch, pat in ARCHETYPE_RULES:
        if re.search(pat, t_low, re.I):
            return arch
    blob = f"{t_low} {(desc or '')[:120]} {' '.join(str(x) for x in (tags or []))}".lower()
    for arch, pat in ARCHETYPE_RULES:
        if re.search(pat, blob, re.I):
            return arch
    return f"unique:{cat or 'general'}"


def _stem_extract_tokens(text):
    raw = re.findall(r"[a-z]{3,}", (text or "").lower())
    out = set()
    for w in raw:
        if w in STYLE_NOISE_WORDS:
            continue
        if len(w) > 5 and w.endswith("ing"):
            w = w[:-3]
        elif len(w) > 4 and w.endswith("ed"):
            w = w[:-2]
        elif len(w) > 4 and w.endswith("es"):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if len(w) >= 3 and w not in STYLE_NOISE_WORDS:
            out.add(w)
    return out


def title_tokens(title):
    """Pure style-stripped title tokens (ZERO description dilution) so 'Personal website' == 'Animated Personal Website'."""
    toks = _stem_extract_tokens(title)
    if not toks:
        # Fallback: keep raw alpha tokens (>=3) excluding trivial stop words when title is all style words
        toks = {w for w in re.findall(r"[a-z]{3,}", (title or "").lower()) if w not in {"the", "and", "for", "with"}}
    return toks


def concept_tokens(title, desc=""):
    """Extract style-stripped functional concept tokens from title + short lead description."""
    return _stem_extract_tokens(f"{title} {(desc or '')[:100]}")


def token_jaccard(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / float(len(a | b))


def build_recent_diversity_state(feed_items):
    """Build rolling 7-day archetype counts + 150-item pure-title & concept fingerprints."""
    recent_7d_arch = {}
    recent_150_tokens = []
    cutoff = (datetime.datetime.now(TZ_CN) - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    for it in (feed_items or [])[:150]:
        t = it.get("title", "")
        e = it.get("essence", "")
        cat = it.get("category", "")
        arch = it.get("archetype") or classify_archetype(t, e, it.get("labels") or [], cat)
        t_toks = title_tokens(t)
        c_toks = concept_tokens(t, e)
        recent_150_tokens.append((it.get("key", ""), arch, t_toks, c_toks))
        if (it.get("discoveredDate") or "") >= cutoff and not arch.startswith("unique:"):
            recent_7d_arch[arch] = recent_7d_arch.get(arch, 0) + 1
    return recent_7d_arch, recent_150_tokens


def is_reskin_duplicate(
    cand_arch,
    cand_title_tokens,
    cand_concept_tokens,
    recent_7d_arch,
    recent_150_tokens,
    today_archs,
    today_title_tokens,
    today_concept_tokens,
    strict=True,
):
    """Return reason string if candidate is a reskinned clone or exceeds archetype diversity cap, else ''."""
    # 1. Hard same-day uniqueness (NEVER relaxed): zero duplicate archetypes on the same day
    if not cand_arch.startswith("unique:") and cand_arch in today_archs:
        return f"same-day archetype duplicate ({cand_arch})"

    # 2. Hard same-day pure-title reskin & subset containment (NEVER relaxed)
    for prev_t in today_title_tokens:
        tsim = token_jaccard(cand_title_tokens, prev_t)
        if tsim >= 0.34:
            return f"same-day title reskin (jaccard={tsim:.2f})"
        if cand_title_tokens and prev_t and (cand_title_tokens <= prev_t or prev_t <= cand_title_tokens):
            return "same-day title subset reskin"

    # 3. Same-day style-stripped concept overlap
    for prev_c in today_concept_tokens:
        sim = token_jaccard(cand_concept_tokens, prev_c)
        if sim >= 0.34:
            return f"same-day concept reskin (jaccard={sim:.2f})"

    # 4. Rolling 150-item cross-history reskin similarity block
    for prev_key, _prev_arch, prev_t, prev_c in recent_150_tokens:
        tsim = token_jaccard(cand_title_tokens, prev_t)
        if tsim >= 0.45:
            return f"history title reskin of {prev_key} (jaccard={tsim:.2f})"
        if len(cand_title_tokens) >= 2 and len(prev_t) >= 2 and (cand_title_tokens <= prev_t or prev_t <= cand_title_tokens):
            return f"history title subset reskin of {prev_key}"
        csim = token_jaccard(cand_concept_tokens, prev_c)
        if csim >= 0.45:
            return f"history concept reskin of {prev_key} (jaccard={csim:.2f})"

    # 5. Rolling 7-day archetype cooldown cap
    if not cand_arch.startswith("unique:"):
        cnt7 = recent_7d_arch.get(cand_arch, 0)
        cap = (1 if cand_arch in STRICT_COOLDOWN_ARCHETYPES else 2) if strict else (2 if cand_arch in STRICT_COOLDOWN_ARCHETYPES else 3)
        if cnt7 >= cap:
            return f"7-day archetype cap reached ({cand_arch}: {cnt7}/{cap})"

    return ""


# ==================== IMAGE QUALITY, VIDEO DECODING & 6-IMAGE BUILDERS ====================
def dhash_64(im):
    gray = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(gray.tobytes())
    bits = 0
    for row in range(8):
        off = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if px[off + col] > px[off + col + 1] else 0)
    return bits


def hamming(a, b):
    return (a ^ b).bit_count()


def visual_richness_score(im):
    thumb = im.convert("RGB").resize((240, 150), Image.Resampling.BILINEAR)
    gray = thumb.convert("L")
    contrast = ImageStat.Stat(gray).stddev[0]
    edges = gray.filter(ImageFilter.FIND_EDGES)
    sharpness = ImageStat.Stat(edges).mean[0]
    hsv = thumb.convert("HSV")
    sat = ImageStat.Stat(hsv).mean[1]
    return contrast * 0.8 + sharpness * 1.4 + min(sat, 120) * 0.25


def resize_ref_jpg(im, max_w=1200, min_w=720):
    fr = im.convert("RGB")
    w, ht = fr.size
    if w > max_w:
        fr = fr.resize((max_w, max(1, int(round(ht * max_w / w)))), Image.Resampling.LANCZOS)
    elif w < 560:
        sc = min(2.0, min_w / max(w, 1))
        fr = fr.resize((int(w * sc), max(1, int(ht * sc))), Image.Resampling.LANCZOS)
    return fr


def save_thumb_webp(pil_im, stem, max_w=360, quality=74):
    """Save a ~6-12 KB 360px static WebP thumbnail into assets/refs/thumbs/<stem>.webp."""
    thumbs_dir = REFS_DIR / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    rgb = pil_im.convert("RGB")
    w, h = rgb.size
    if w > max_w:
        rgb = rgb.resize((max_w, max(1, int(round(h * max_w / w)))), Image.Resampling.LANCZOS)
    rgb.save(thumbs_dir / f"{stem}.webp", format="WEBP", quality=quality, method=4)


def encode_animated_webp(frames, durations, out_path, max_kb=240):
    """Save fast-loading smooth animated WebP (up to 600px wide, 12-16 smooth frames, <= 240 KB)."""
    attempts = [
        (600, 16, 72),
        (560, 15, 68),
        (520, 14, 62),
        (480, 12, 58),
    ]
    for target_w, max_frames, qual in attempts:
        n = len(frames)
        if n > max_frames:
            idxs = [int(round(i * (n - 1) / (max_frames - 1))) for i in range(max_frames)]
            stride = n / max_frames
            sel_frames = [frames[i] for i in idxs]
            sel_durs = [max(75, min(280, int(durations[i] * stride))) for i in idxs]
        else:
            sel_frames = list(frames)
            sel_durs = [max(75, min(280, int(d))) for d in durations]

        scaled = []
        for fr in sel_frames:
            rgb = fr.convert("RGB")
            w, h = rgb.size
            if w > target_w:
                rgb = rgb.resize((target_w, max(1, int(round(h * target_w / w)))), Image.Resampling.LANCZOS)
            scaled.append(rgb)

        buf = io.BytesIO()
        scaled[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=scaled[1:],
            duration=sel_durs,
            loop=0,
            quality=qual,
            method=4,
        )
        data = buf.getvalue()
        if len(data) <= max_kb * 1024 or target_w == attempts[-1][0]:
            out_path.write_bytes(data)
            return len(scaled), len(data)
    return 0, 0


def pick_5_best_diverse_frames(frames):
    n = len(frames)
    if n < 5:
        raise ValueError(f"Only {n} frames available")

    scores = [visual_richness_score(f) for f in frames]
    hashes = [dhash_64(f) for f in frames]

    picked = []
    for seg in range(5):
        lo = int(n * (seg / 5.0))
        hi = max(lo + 1, int(n * ((seg + 1) / 5.0)))
        best_i = max(range(lo, min(hi, n)), key=lambda idx: scores[idx])
        picked.append(best_i)

    avg_richness = sum(scores[i] for i in picked) / 5.0
    if avg_richness < 18.0:
        raise ValueError(f"Frames failed visual richness gate (score={avg_richness:.1f} < 18.0)")

    pair_dists = [hamming(hashes[picked[a]], hashes[picked[b]]) for a in range(5) for b in range(a + 1, 5)]
    mean_dist = sum(pair_dists) / max(len(pair_dists), 1)
    # 3D turntables & steady-HUD 3D games move mainly inside the center viewport, where coarse 9x8 dhash can be 1.0-2.8.
    # Measure center-viewport RGB pixel MAD alongside dhash so only genuinely frozen videos are rejected!
    from PIL import ImageChops
    thumbs = []
    for idx_f in picked:
        im = frames[idx_f].convert("RGB")
        w0, h0 = im.size
        crop = im.crop((int(w0 * 0.12), int(h0 * 0.12), int(w0 * 0.88), int(h0 * 0.88)))
        thumbs.append(crop.resize((160, 100), Image.Resampling.BILINEAR))
    mads = [
        sum(ImageStat.Stat(ImageChops.difference(thumbs[a], thumbs[b])).mean) / 3.0
        for a in range(5) for b in range(a + 1, 5)
    ]
    mean_mad = sum(mads) / max(len(mads), 1)
    if mean_dist < 1.0 and mean_mad < 1.6:
        raise ValueError(f"Frames frozen/static (dhash={mean_dist:.1f}, center_mad={mean_mad:.1f})")

    return [frames[i] for i in picked], avg_richness


def decode_mp4_frames(mp4_bytes, num_frames=22, max_w=1200):
    ffmpeg = get_ffmpeg_bin()
    if not ffmpeg:
        raise RuntimeError("ffmpeg binary unavailable")
    with tempfile.TemporaryDirectory(prefix="dd_mp4_") as td:
        in_mp4 = Path(td) / "in.mp4"
        in_mp4.write_bytes(mp4_bytes)

        probe = subprocess.run([ffmpeg, "-i", str(in_mp4)], capture_output=True, text=True, timeout=15)
        err_txt = probe.stderr or ""
        m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err_txt)
        m_res = re.search(r"Stream.*Video:.*?,\s*(\d{3,4})x(\d{3,4})", err_txt)
        if not m_res:
            raise ValueError("Could not probe MP4 resolution")
        nat_w, nat_h = int(m_res.group(1)), int(m_res.group(2))
        if nat_w < 540 or nat_h < 300:
            raise ValueError(f"MP4 resolution too low: {nat_w}x{nat_h}")

        dur_s = 8.0
        if m_dur:
            dur_s = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
        if dur_s < 1.2:
            raise ValueError(f"MP4 too short ({dur_s:.2f}s)")

        fps = num_frames / max(dur_s, 1.5)
        out_pat = str(Path(td) / "f_%03d.png")
        vf = f"fps={fps:.4f},scale='min({max_w},iw)':-2:flags=lanczos"
        res = subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(in_mp4), "-vf", vf, "-frames:v", str(num_frames + 2), out_pat],
            capture_output=True, text=True, timeout=45,
        )
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg decode failed: {res.stderr[:140]}")

        frame_files = sorted(Path(td).glob("f_*.png"))
        if len(frame_files) < 6:
            raise ValueError(f"ffmpeg extracted too few frames ({len(frame_files)})")

        frames = []
        for fp in frame_files[:num_frames]:
            with Image.open(fp) as im:
                frames.append(im.convert("RGB").copy())
        per_dur_ms = max(90, min(210, int((min(dur_s, 12.0) * 1000) / max(len(frames), 1))))
        return frames, [per_dur_ms] * len(frames), (nat_w, nat_h)


_SKILLRY_CATALOG = None
_VF_SPEC_CACHE = {}
_VF_LIVE_MODELS_CACHE = None
LIVE_PAGES_BASE = "https://huanghd1.github.io/dong-wanzhao/"
SKILLRY_NON_MODEL_ROUTES = {
    "skills", "all", "ai-motion-graphics", "product-launch-video",
    "manus-2-launch-video", "youtube-animations", "launch-video",
}


def _read_js_string_at(text, start_idx):
    """Read a JS double-quoted string or template backtick literal starting at start_idx."""
    n = len(text)
    if start_idx >= n or text[start_idx] not in ('"', "`"):
        return "", start_idx
    quote = text[start_idx]
    out = []
    i = start_idx + 1
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt == "r":
                pass
            elif nxt == "t":
                out.append("\t")
            elif nxt == "x" and i + 3 < n and re.match(r"[0-9a-fA-F]{2}", text[i + 2 : i + 4]):
                out.append(chr(int(text[i + 2 : i + 4], 16)))
                i += 4
                continue
            elif nxt == "u" and i + 5 < n and re.match(r"[0-9a-fA-F]{4}", text[i + 2 : i + 6]):
                out.append(chr(int(text[i + 2 : i + 6], 16)))
                i += 6
                continue
            else:
                out.append(nxt)
            i += 2
            continue
        if ch == quote:
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return "".join(out), i


def _extract_js_str_field(chunk, key):
    m = re.search(rf'(?<![A-Za-z0-9_]){re.escape(key)}:(["`])', chunk)
    if not m:
        return ""
    val, _ = _read_js_string_at(chunk, m.start(1))
    return val.strip()


def _skillry_route_to_model_name(route, page_title=""):
    """Turn a dynamic skillry.dev /ai-videos/<route> into a crisp display model name."""
    rt = (route or "").strip().lower()
    if rt in ("fable5-2", "fable-5-2", "claude-fable-5-2"):
        return "Claude Fable 5.2"
    if rt in ("opus-5-5", "claude-opus-5-5"):
        return "Claude Opus 5.5"
    if rt in ("sonnet-5-5", "claude-sonnet-5-5"):
        return "Claude Sonnet 5.5"
    # Extract model name from <title> like "Gemini 4 Argon videos: ..." or "Claude 6 videos: ..."
    m = re.match(r"([A-Za-z0-9 ._-]{3,36}?)\s+videos\b", clean_plain_text(page_title, 90), re.I)
    if m:
        nm = re.sub(r"^(?:awesome|best|top)\s+", "", m.group(1).strip(), flags=re.I).strip()
        if re.match(r"^(?:opus|sonnet|haiku|fable|mythos)\b", nm, re.I):
            nm = "Claude " + nm
        return nm
    # Fallback: humanize route slug (e.g. "claude-6-opus" -> "Claude 6 Opus", "kimi-k3-1" -> "Kimi K3.1")
    pretty = re.sub(r"(\d)-(\d)", r"\1.\2", rt).replace("-", " ").title()
    if re.match(r"^(?:Opus|Sonnet|Haiku|Fable|Mythos)\b", pretty):
        pretty = "Claude " + pretty
    return pretty


def _derive_concise_title_from_prompt(prompt_text, slug=""):
    """Turn an Opus 5.5 / SSR verbatim prompt into a crisp 16-76 char display title; reject casual tweet chatter."""
    txt = re.sub(r"<[^>]+>", " ", prompt_text or "")
    txt = re.sub(r"\s+", " ", txt).strip().strip('"').strip("'")
    # Reject raw system-instruction prompts or first-person Twitter commentary
    if not txt or len(txt) < 16 or re.search(r"[\u3040-\u30ff\uac00-\ud7af]", txt[:120]) or re.match(
        r"^(?://|ask me|you are|system|role:|instructions?:|i\s+(?:guess|have|just|was|am|'ve|'m|think|tried|asked)|we\s+|so\s+i\s+|finally\s+|today\s+|check\s+out\s+|here'?s\s+my\s+|just\s+|ok\s+|wow\s+|this\s+is\s+crazy|(?:claude\s+)?(?:code\b|opus|fable|sonnet|gpt|gemini|deepseek)\s*[\d(])",
        txt,
        re.I,
    ):
        return ""
    if "@" in txt[:80] or "http" in txt[:80] or "//" in txt[:40]:
        return ""
    # Strip polite lead-ins like "Build me ", "Create a ", "Make a ", "I want you to build "
    cleaned = re.sub(
        r"^(?:please\s+|can\s+you\s+|i\s+want\s+you\s+to\s+|help\s+me\s+)?(?:build|create|make|design|generate|code|write)\s+(?:me\s+)?(?:a\s+|an\s+)?",
        "",
        txt,
        flags=re.I,
    ).strip()
    first = re.split(
        r"(?<!\d)\.(?!\d|js\b)|[!?\n;]|(?:\s+where\s+the\s+players\s+)|(?:\s+that\s+lets\s+you\s+)|(?:\s+using\s+only\s+)",
        cleaned,
        maxsplit=1,
    )[0].strip(" ,:-")
    if len(first) < 14:
        first = cleaned[:72]
    if len(first) > 76:
        first = first[:76].rsplit(" ", 1)[0].strip(" ,:-")
    if first.count("(") != first.count(")"):
        first = re.sub(r"\s*\([^)]*$", "", first).strip(" ,:-")
    if len(first.split()) < 3 or len(first) < 14:
        return ""
    return first[0].upper() + first[1:]


def _parse_skillry_records_from_text(blob_txt, route, model_name, model_family, ssr_elite_only=False):
    """Parse modern JSON.parse(`[...]`) Skillry bundles (e.g. GPT-6.3 Astra), legacy JS object bundles, AND elite-washed SSR records."""
    recs = []

    # Format A1: Modern JSON.parse(`[{"slug":"...", ...}]`) bundle (GPT-6.3 Astra & future Skillry model bundles!)
    m_jp = re.search(r'JSON\.parse\((`)\[\{"slug":', blob_txt)
    if m_jp:
        try:
            i = m_jp.start(1) + 1
            n_len = len(blob_txt)
            buf = []
            while i < n_len:
                ch = blob_txt[i]
                if ch == "\\" and i + 1 < n_len:
                    nxt = blob_txt[i + 1]
                    buf.append(nxt if nxt in ("\\", "`", "$") else ("\\" + nxt))
                    i += 2
                    continue
                if ch == "`":
                    break
                buf.append(ch)
                i += 1
            raw_json = "".join(buf)
            arr = json.loads(raw_json)
            if isinstance(arr, list):
                for obj in arr:
                    if not isinstance(obj, dict):
                        continue
                    slug = str(obj.get("slug") or "").strip()
                    if not slug or len(slug) < 4 or "/" in slug:
                        continue
                    video_key = str(obj.get("videoKey") or "").strip()
                    preview_key = str(obj.get("previewKey") or "").strip()
                    mp4_url = (
                        f"https://media.skillry.dev/{video_key.lstrip('/')}"
                        if video_key
                        else (f"https://media.skillry.dev/{preview_key.lstrip('/')}" if preview_key else str(obj.get("remakePreviewUrl") or obj.get("originalPreviewUrl") or ""))
                    )
                    if not mp4_url:
                        continue
                    pr_val = obj.get("prompt")
                    prompt_text = (pr_val.get("text") if isinstance(pr_val, dict) else str(pr_val or "")).strip()
                    title = str(obj.get("title") or "").strip() or _derive_concise_title_from_prompt(prompt_text, slug)
                    if not title or len(title) < 6:
                        continue
                    poster_key = str(obj.get("posterKey") or "").strip()
                    poster_url = f"https://media.skillry.dev/{poster_key.lstrip('/')}" if poster_key else str(obj.get("posterUrl") or "")
                    tech_tags = [str(x).strip() for x in (obj.get("techTags") or []) if str(x).strip()][:6]
                    rec = {
                        "slug": slug,
                        "route": route,
                        "modelName": model_name,
                        "modelFamily": model_family,
                        "title": title,
                        "titleZh": str(obj.get("titleZh") or "").strip(),
                        "authorHandle": str(obj.get("authorHandle") or "").strip(),
                        "postUrl": str(obj.get("postUrl") or "").strip(),
                        "postText": str(obj.get("postText") or "").strip(),
                        "category": str(obj.get("category") or "").strip(),
                        "techTags": tech_tags,
                        "videoKey": video_key,
                        "mp4Url": mp4_url,
                        "previewMp4Url": f"https://media.skillry.dev/{preview_key.lstrip('/')}" if preview_key else "",
                        "posterUrl": poster_url,
                        "demoUrl": str(obj.get("demoUrl") or "").strip(),
                        "postedAt": str(obj.get("postedAt") or obj.get("addedAt") or "").strip(),
                        "promptText": prompt_text,
                        "pageUrl": f"https://skillry.dev/ai-videos/{route}/{slug}",
                    }
                    if obj.get("width"):
                        rec["width"] = int(obj["width"])
                    if obj.get("height"):
                        rec["height"] = int(obj["height"])
                    if obj.get("durationSeconds"):
                        rec["durationSeconds"] = float(obj["durationSeconds"])
                    recs.append(rec)
                if recs:
                    return recs
        except Exception as e:
            print(f"    [WARN] skillry JSON.parse decode failed for {route}: {e}", file=sys.stderr, flush=True)

    parts = blob_txt.split('{slug:"')
    for part in parts[1:]:
        slug, _ = _read_js_string_at('"' + part, 0)
        if not slug or len(slug) < 4 or "/" in slug:
            continue
        # Only take bounded object slice so regexes don't bleed into the next record
        chunk = part[:2600]
        title = _extract_js_str_field(chunk, "title")
        title_zh = _extract_js_str_field(chunk, "titleZh")
        author = _extract_js_str_field(chunk, "authorHandle")
        post_url = _extract_js_str_field(chunk, "postUrl")
        post_text = _extract_js_str_field(chunk, "postText")
        cat_raw = _extract_js_str_field(chunk, "category")
        video_key = _extract_js_str_field(chunk, "videoKey")
        preview_key = _extract_js_str_field(chunk, "previewKey")
        demo_url = _extract_js_str_field(chunk, "demoUrl")
        posted_at = _extract_js_str_field(chunk, "postedAt") or _extract_js_str_field(chunk, "addedAt")
        remake_mp4 = _extract_js_str_field(chunk, "remakePreviewUrl")
        orig_mp4 = _extract_js_str_field(chunk, "originalPreviewUrl")
        poster_url = _extract_js_str_field(chunk, "remakePosterUrl") or _extract_js_str_field(chunk, "posterUrl")

        prompt_text = ""
        m_pr_obj = re.search(r'prompt:\{text:(["`])', chunk)
        if m_pr_obj:
            ptxt, _ = _read_js_string_at(chunk, m_pr_obj.start(1))
            prompt_text = ptxt.strip().strip('"').strip()
        else:
            direct_pr = _extract_js_str_field(chunk, "prompt")
            if direct_pr:
                prompt_text = direct_pr.strip().strip('"').strip()

        tech_tags = []
        m_tags = re.search(r"techTags:[^[]*\[([^\]]{1,240})\]", chunk)
        if m_tags:
            tech_tags = re.findall(r'"([^"]{1,32})"', m_tags.group(1))

        mp4_url = ""
        preview_mp4_url = f"https://media.skillry.dev/{preview_key.lstrip('/')}" if preview_key else ""
        if video_key:
            mp4_url = f"https://media.skillry.dev/{video_key.lstrip('/')}"
        elif preview_mp4_url:
            mp4_url = preview_mp4_url
        elif remake_mp4 or orig_mp4:
            mp4_url = remake_mp4 or orig_mp4
        if not mp4_url:
            continue

        if ssr_elite_only:
            if len(prompt_text) < 45:
                continue
            if not ELITE_3D_CRAFT_RE.search(f"{title} {title_zh} {prompt_text[:280]}"):
                continue
            if not title:
                title = _derive_concise_title_from_prompt(prompt_text, slug)
            if not title or len(title) < 12 or RAW_TWEET_TITLE_RE.search(title):
                continue
        else:
            if not title:
                title = _derive_concise_title_from_prompt(prompt_text, slug)
            if not title or len(title) < 6:
                continue

        rec = {
            "slug": slug,
            "route": route,
            "modelName": model_name,
            "modelFamily": model_family,
            "title": title,
            "titleZh": title_zh,
            "authorHandle": author,
            "postUrl": post_url,
            "postText": post_text,
            "category": cat_raw,
            "techTags": tech_tags,
            "videoKey": video_key,
            "mp4Url": mp4_url,
            "previewMp4Url": preview_mp4_url,
            "posterUrl": poster_url,
            "demoUrl": demo_url,
            "postedAt": posted_at,
            "promptText": prompt_text,
            "pageUrl": f"https://skillry.dev/ai-videos/{route}/{slug}",
        }
        m_w = re.search(r"(?<![A-Za-z0-9_])width:(\d+)", chunk)
        m_h = re.search(r"(?<![A-Za-z0-9_])height:(\d+)", chunk)
        m_d = re.search(r"(?<![A-Za-z0-9_])durationSeconds:(\d+(?:\.\d+)?)", chunk)
        if m_w:
            rec["width"] = int(m_w.group(1))
        if m_h:
            rec["height"] = int(m_h.group(1))
        if m_d:
            rec["durationSeconds"] = float(m_d.group(1))
        recs.append(rec)
    return recs


def _parse_skillry_v2_main_bundle(main_js, page_html, route, model_name, model_family):
    """
    Decode Skillry v2 X-viral model catalogs embedded in /assets/main-*.js
    (e.g. Claude Opus 5.6: 254 X showcases with en/zh/cat/author/post/quote/prompt/media -> w1280.mp4 / w1920.mp4,
    and any future Claude 6 / Opus 5.7 / GPT-6.4 routes using the same architecture!).
    """
    if not main_js or not page_html:
        return []
    hashes = list(dict.fromkeys(re.findall(rf"{re.escape(route)}/([a-z0-9]{{8,24}})/cover\.webp", page_html, re.I)))
    arr = None
    for h_tok in hashes[:6]:
        pos = main_js.find(h_tok)
        if pos < 0:
            continue
        st = main_js.rfind("JSON.parse(", 0, pos)
        if st < 0 or pos - st > 350000:
            continue
        q = main_js[st + 11]
        if q not in ("`", '"', "'"):
            continue
        p = st + 12
        n_len = len(main_js)
        buf = []
        while p < n_len:
            ch = main_js[p]
            if ch == "\\" and p + 1 < n_len:
                nx = main_js[p + 1]
                buf.append(nx if nx in ("\\", q, "$") else ("\\" + nx))
                p += 2
                continue
            if ch == q:
                break
            buf.append(ch)
            p += 1
        try:
            cand_arr = json.loads("".join(buf))
            if isinstance(cand_arr, list) and cand_arr and isinstance(cand_arr[0], dict) and cand_arr[0].get("media"):
                arr = cand_arr
                break
        except Exception:
            continue
    if not arr:
        return []

    m_up = re.search(r'"uploadDate":"(20\d\d-\d\d-\d\d)', page_html)
    upload_dt = m_up.group(1) if m_up else today_dash()
    cat_map = {
        "games": "game",
        "game": "game",
        "3d": "3d",
        "science": "interactive",
        "products": "interactive",
        "product": "interactive",
        "interactive": "interactive",
        "stories": "motion",
        "motion": "motion",
    }
    recs = []
    for obj in arr:
        if not isinstance(obj, dict):
            continue
        media = str(obj.get("media") or "").strip()
        en = str(obj.get("en") or "").strip()
        zh = str(obj.get("zh") or "").strip()
        wid = str(obj.get("id") or media[:10]).strip()
        if not media or not en:
            continue
        cat_orig = str(obj.get("cat") or "").strip().lower()
        cat_mapped = cat_map.get(cat_orig, cat_orig or "interactive")
        slug = f"{route}-{wid}-{media[:8]}"
        post_url = str(obj.get("post") or "").strip()
        recs.append({
            "slug": slug,
            "route": route,
            "modelName": model_name,
            "modelFamily": model_family,
            "title": en,
            "titleZh": zh,
            "authorHandle": str(obj.get("author") or "").strip(),
            "postUrl": post_url,
            "postText": str(obj.get("quote") or "").strip(),
            "category": cat_mapped,
            "techTags": [t for t in (obj.get("cat"), obj.get("skillName"), "X Viral Showcase") if t][:4],
            "videoKey": f"{route}/{media}/w1280.mp4",
            "mp4Url": f"https://media.skillry.dev/{route}/{media}/w1280.mp4",
            "previewMp4Url": f"https://media.skillry.dev/{route}/{media}/w1920.mp4",
            "posterUrl": f"https://media.skillry.dev/{route}/{media}/cover.webp",
            "demoUrl": post_url,
            "postedAt": upload_dt,
            "promptText": str(obj.get("prompt") or "").strip(),
            "pageUrl": f"https://skillry.dev/ai-videos/{route}?video={wid}",
            "width": int(obj.get("width") or 1920),
            "height": int(obj.get("height") or 1080),
            "durationSeconds": float(obj.get("seconds") or 15),
        })
    return recs


def fetch_skillry_all_catalogs(discover_all_routes=True):
    """
    Dynamically discover curated X-viral model showcase routes on skillry.dev/ai-videos
    supporting BOTH legacy *-videos-data-*.js bundles AND modern Skillry v2 main-*.js embedded catalogs
    (e.g. Claude Opus 5.6, GPT-6.3 Astra, Claude Fable 5.2, and any future Claude 6 / GPT-6.4 releases).
    Returns dict[slug_lower -> record].
    """
    global _SKILLRY_CATALOG
    if _SKILLRY_CATALOG is not None:
        return _SKILLRY_CATALOG

    catalog = {}
    live_models, _ = fetch_vibefather_live_models()
    routes = ["opus-5-6", "gpt-astra-6-3", "fable5-2"]
    skip_non_model = set(SKILLRY_NON_MODEL_ROUTES) | {"ai-motion-graphics", "manus-2-launch-video", "product-launch-video", "fable-5-5", "opus-5-5", "sonnet-5-5", "gemini-4-argon", "kimi-k3-1"}
    if discover_all_routes:
        hub_html = fetch_text("https://skillry.dev/ai-videos", timeout=16)
        if hub_html:
            found = sorted(set(re.findall(r"/ai-videos/([a-z0-9][a-z0-9._-]{1,36})", hub_html, re.I)))
            for rt in found:
                rtl = rt.lower()
                if rtl in skip_non_model or "/" in rtl:
                    continue
                if rtl not in routes:
                    routes.append(rtl)

    main_js_cache = {}
    for rt in routes[:12]:
        try:
            page_html = fetch_text(f"https://skillry.dev/ai-videos/{rt}", timeout=18)
            if not page_html:
                continue
            m_t = re.search(r"<title>(.*?)</title>", page_html, re.I | re.S)
            page_title = m_t.group(1) if m_t else ""
            model_name = _skillry_route_to_model_name(rt, page_title)
            model_family, model_name = infer_model_info(model_name, "", f"{rt} {page_title}")
            if is_obsolete_model(model_name, live_models):
                print(
                    f"    [skillry] /ai-videos/{rt:16s} -> skipped obsolete model ({model_name})",
                    flush=True,
                )
                continue

            m_js = re.search(r"/assets/[a-z0-9_-]*videos-data-[A-Za-z0-9_-]+\.js", page_html, re.I)
            recs = []
            mode = "bundle"
            if m_js:
                js_txt = fetch_text(f"https://skillry.dev{m_js.group(0)}", timeout=22)
                if js_txt:
                    recs = _parse_skillry_records_from_text(js_txt, rt, model_name, model_family, ssr_elite_only=False)
            if not recs:
                m_main = re.search(r"/assets/main-[A-Za-z0-9_-]+\.js", page_html, re.I)
                if m_main:
                    mp = m_main.group(0)
                    if mp not in main_js_cache:
                        main_js_cache[mp] = fetch_text(f"https://skillry.dev{mp}", timeout=26)
                    recs = _parse_skillry_v2_main_bundle(main_js_cache[mp], page_html, rt, model_name, model_family)
                    if recs:
                        mode = "v2-main"
            if not recs and '{slug:"' in page_html and model_family == "claude" and is_dynamic_claude_flagship(model_name, live_models):
                mode = "elite-ssr"
                recs = _parse_skillry_records_from_text(page_html, rt, model_name, model_family, ssr_elite_only=True)
            if not recs:
                print(
                    f"    [skillry] /ai-videos/{rt:16s} -> skipped (no curated editorial bundle)",
                    flush=True,
                )
                continue

            if recs:
                newest = max((r.get("postedAt") or "" for r in recs), default="")[:10]
                for r in recs:
                    k = r["slug"].lower()
                    if k not in catalog:
                        catalog[k] = r
                print(
                    f"    [skillry] /ai-videos/{rt:16s} -> {model_name:18s} ({model_family:6s}) | "
                    f"{len(recs):3d} {mode} works (newest={newest or '?'})",
                    flush=True,
                )
        except Exception as e:
            print(f"    [WARN] skillry route {rt} failed: {e}", file=sys.stderr, flush=True)

    _SKILLRY_CATALOG = catalog
    return _SKILLRY_CATALOG


def fetch_skillry_fable52_catalog():
    """Backward-compatible alias returning the unified multi-model Skillry catalog."""
    return fetch_skillry_all_catalogs(discover_all_routes=True)


def fetch_vibefather_specs(slug):
    """Fetch real DESIGN.md & prompt.md from awesome-vibe-coding-websites for a VibeFather template slug."""
    key = (slug or "").strip().lower()
    if not key:
        return {}
    if key in _VF_SPEC_CACHE:
        return _VF_SPEC_CACHE[key]

    base = f"https://raw.githubusercontent.com/liyupi/awesome-vibe-coding-websites/main/templates/{key}"
    design_md = fetch_text(f"{base}/DESIGN.md", timeout=12)
    if design_md.startswith("404"):
        design_md = ""
    prompt_md = fetch_text(f"{base}/prompt.md", timeout=12)
    if prompt_md.startswith("404"):
        prompt_md = ""
    if not prompt_md:
        prompt_md = fetch_text(f"{base}/PROMPT.md", timeout=10)
        if prompt_md.startswith("404"):
            prompt_md = ""

    spec = {
        "colors": [],
        "fonts": [],
        "brief": "",
        "layout": "",
        "motion": "",
        "redlines": [],
        "originalPrompt": "",
    }

    if design_md:
        # 1. Named YAML color tokens
        named_colors = []
        in_colors = False
        for line in design_md.splitlines():
            s = line.strip()
            if re.match(r"^colors:\s*$", s):
                in_colors = True
                continue
            if in_colors:
                if line and not line[0].isspace():
                    in_colors = False
                else:
                    mc = re.match(r'^([a-zA-Z0-9_-]+):\s*"?(#[0-9A-Fa-f]{6})"?', s)
                    if mc:
                        tok, hx = mc.group(1), mc.group(2).upper()
                        if all(x[1] != hx for x in named_colors):
                            named_colors.append((tok, hx))
        if not named_colors:
            for hx in list(dict.fromkeys(re.findall(r"#[0-9A-Fa-f]{6}\b", design_md)))[:6]:
                named_colors.append(("", hx.upper()))
        spec["colors"] = named_colors[:6]

        # 2. Typography families & weights
        fonts = []
        for mf in re.finditer(r'family:\s*"([^"]{2,48})"(?:,\s*weights:\s*\[([^\]]+)\])?', design_md):
            fam = mf.group(1).strip()
            wts = re.sub(r"\s+", "", mf.group(2) or "").replace(",", "/")
            entry = f"{fam}（{wts}）" if wts else fam
            if not any(fam.lower() in existing.lower() for existing in fonts):
                fonts.append(entry)
        if not fonts:
            for mf in re.finditer(r"(?:font-family|display|heading|body|mono)[^\n:]*[:：]\s*`?([A-Za-z][A-Za-z0-9\s,'\"-]+)`?", design_md, re.I):
                val = mf.group(1).strip().strip("`'\" ")
                if 2 <= len(val) <= 44 and val not in fonts:
                    fonts.append(val)
        spec["fonts"] = fonts[:4]

        # 3. Extract markdown body sections for layout / motion / guardrails
        body = re.sub(r"^---[\s\S]*?---\s*", "", design_md).strip()
        cur_sec = ""
        layout_pts, motion_pts, redline_pts = [], [], []
        for raw_line in body.splitlines():
            s = raw_line.strip()
            if s.startswith("## "):
                cur_sec = s[3:].strip().lower()
                continue
            if not s or s.startswith("#") or s.startswith("```"):
                continue
            cleaned = re.sub(r"^[-*•]\s*", "", s)
            cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
            cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned).strip()
            if len(cleaned) < 12:
                continue
            if any(k in cur_sec for k in ("avoid", "don't", "dont", "anti", "never", "guardrail", "constraint")) or re.match(r"^(?:never|avoid|don't|do not)\b", cleaned, re.I):
                if len(redline_pts) < 3:
                    redline_pts.append(cleaned[:140])
            elif any(k in cur_sec for k in ("motion", "animation", "interaction", "micro", "hover", "3d", "canvas", "shader")):
                if len(motion_pts) < 2:
                    motion_pts.append(cleaned[:130])
            elif any(k in cur_sec for k in ("layout", "section", "structure", "grid", "spacing", "hero", "composition", "overview")):
                if len(layout_pts) < 2:
                    layout_pts.append(cleaned[:130])
        spec["layout"] = "；".join(layout_pts)[:180]
        spec["motion"] = "；".join(motion_pts)[:180]
        spec["redlines"] = redline_pts

    if prompt_md:
        # Extract ## Brief and build clean compact executable prompt (<= 1350 chars)
        m_brief = re.search(r"##\s*Brief\s*\n+([\s\S]+?)(?=\n##\s|\Z)", prompt_md, re.I)
        if m_brief:
            brief_clean = re.sub(r"\s+", " ", m_brief.group(1)).strip()
            spec["brief"] = brief_clean[:240]
        # Clean markdown keeping structure up to 1350 chars at paragraph boundary
        cleaned_prompt = prompt_md.strip()
        if len(cleaned_prompt) > 1350:
            cut = cleaned_prompt[:1350]
            nl = cut.rfind("\n\n")
            if nl > 850:
                cut = cut[:nl]
            cleaned_prompt = cut.rstrip() + "\n\n（完整原版 Prompt 与 DESIGN.md 见来源页面）"
        spec["originalPrompt"] = cleaned_prompt

    _VF_SPEC_CACHE[key] = spec
    return spec


def extract_visual_palette(refs, allow_remote_fallback=False):
    """Measure real dominant #HEX swatches & lighting mood directly from the work's own HD static frames."""
    imgs = []
    static_refs = [r for r in (refs or []) if (r.get("src") or "").lower().endswith((".jpg", ".jpeg", ".png"))]
    candidates = static_refs[:3] if static_refs else (refs or [])[:1]
    for r in candidates:
        rel = (r.get("src") or "").lstrip("./")
        if not rel:
            continue
        fp = ROOT / rel
        if fp.exists():
            try:
                with Image.open(fp) as im:
                    imgs.append(im.convert("RGB").resize((160, 100), Image.Resampling.BILINEAR))
            except Exception:
                continue
        elif allow_remote_fallback and not imgs:
            try:
                raw = fetch_bytes(LIVE_PAGES_BASE + rel, timeout=14, retries=0, max_bytes=4 * 1024 * 1024)
                with Image.open(io.BytesIO(raw)) as im:
                    imgs.append(im.convert("RGB").resize((160, 100), Image.Resampling.BILINEAR))
            except Exception:
                continue

    if not imgs:
        return None

    # Combine sampled images into one strip so palette reflects the whole work consistently
    strip = Image.new("RGB", (160 * len(imgs), 100))
    for i, im in enumerate(imgs):
        strip.paste(im, (i * 160, 0))

    # Measure mean luminance & saturation
    small = strip.resize((96, 32), Image.Resampling.BILINEAR)
    px = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
    lums, sats = [], []
    for r, g, b in px:
        _, l_val, s_val = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        lums.append(l_val)
        sats.append(s_val)
    avg_l = sum(lums) / max(len(lums), 1)
    avg_s = sum(sats) / max(len(sats), 1)
    lum_spread = (max(lums) - min(lums)) if lums else 0.5

    if avg_l < 0.28:
        mood = "暗场高对比" if lum_spread > 0.55 else "深色沉浸影棚"
    elif avg_l > 0.68:
        mood = "高明度明快" if avg_s > 0.25 else "浅色编辑极简"
    else:
        mood = "高饱和撞色" if avg_s > 0.36 else "中性光影层次"

    q = strip.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)

    swatches = []
    for cnt, idx in counts:
        if idx * 3 + 2 >= len(pal):
            continue
        rgb = (pal[idx * 3], pal[idx * 3 + 1], pal[idx * 3 + 2])
        if any(sum(abs(a - b) for a, b in zip(rgb, prev[1])) < 48 for prev in swatches):
            continue
        h_v, l_v, s_v = colorsys.rgb_to_hls(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
        chroma = s_v * (1.0 - abs(2.0 * l_v - 1.0))
        swatches.append((cnt, rgb, l_v, chroma, f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"))
        if len(swatches) >= 8:
            break

    if not swatches:
        return None

    base = swatches[0]
    others = swatches[1:]
    accent = max(others, key=lambda x: x[3]) if others else None
    if accent and accent[3] < 0.14:
        accent = None
    light = max(swatches, key=lambda x: x[2])
    dark = min(swatches, key=lambda x: x[2])

    ordered = []
    seen_hx = set()

    def add_sw(label, sw):
        if sw and sw[4] not in seen_hx:
            seen_hx.add(sw[4])
            ordered.append(f"{label} {sw[4]}")

    add_sw("主底", base)
    if avg_l < 0.45:
        add_sw("高光/文字", light)
    else:
        add_sw("深墨", dark)
    if accent:
        add_sw("核心强调", accent)
    for sw in others:
        if len(ordered) >= 5:
            break
        add_sw("辅色", sw)

    return {
        "mood": mood,
        "summary": f"{mood} · " + " / ".join(ordered[:5]),
        "hexes": [s[4] for s in swatches[:5]],
        "is_dark": avg_l < 0.42,
    }


def resolve_skillry_hd_mp4(page_url):
    """Fetch full HD MP4 from ANY skillry.dev/ai-videos/<model-route>/<slug> catalog or page."""
    m = re.search(r"skillry\.dev/ai-videos/([^/]+)/([^/?#]+)", page_url or "", re.I)
    if not m:
        return ""
    slug = m.group(2).strip("/").lower()
    cat = fetch_skillry_all_catalogs()
    rec = cat.get(slug)
    if rec and rec.get("mp4Url"):
        return rec["mp4Url"]
    if rec and rec.get("videoKey"):
        return f"https://media.skillry.dev/{rec['videoKey'].lstrip('/')}"
    page = fetch_text(page_url, timeout=14)
    if not page:
        return ""
    mp4s = sorted(set(re.findall(r'https://media\.skillry\.dev/[^\s"\'<>\\]+?\.mp4', page)))
    if not mp4s:
        return ""
    non_1920 = [u for u in mp4s if ".w1920." not in u]
    return non_1920[0] if non_1920 else mp4s[0]


def save_ai_6_refs(prefix, cand, max_webp_kb=240):
    """Strict 6-image builder for Track A (Real AI Works): 1 smooth animated .webp (<=240KB) + 5 progressive HD .jpgs + 6 fast thumbs."""
    title = cand.get("title", "精选 AI 作品")
    source = cand.get("source", "AI Showcase")
    mp4_url = (cand.get("mp4Url") or "").strip()
    preview_mp4_url = (cand.get("previewMp4Url") or "").strip()
    webp_url = (cand.get("animatedWebp") or "").strip()

    # For Claude Fable 5.2 (skillry.dev), upgrade from tiny 416x234 README webp to real 1080p HD MP4!
    if not mp4_url and cand.get("source") == "Fable5.2-Showcase" and get_ffmpeg_bin():
        mp4_url = resolve_skillry_hd_mp4(cand.get("url"))

    frames, durations, nat_size = None, None, (0, 0)
    raw_webp = None

    mp4_attempts = []
    if mp4_url:
        mp4_attempts.append((mp4_url, 45, 95 * 1024 * 1024))
    if preview_mp4_url and preview_mp4_url != mp4_url:
        mp4_attempts.append((preview_mp4_url, 22, 24 * 1024 * 1024))

    if mp4_attempts and get_ffmpeg_bin():
        for try_url, try_to, try_max in mp4_attempts:
            try:
                mp4_bytes = fetch_bytes(try_url, timeout=try_to, retries=1, max_bytes=try_max)
                # Auto-detect animated GIF/WebP served from extensionless URLs (e.g. GitHub user-attachments)
                if mp4_bytes[:6] in (b"GIF87a", b"GIF89a") or (mp4_bytes[:4] == b"RIFF" and mp4_bytes[8:12] == b"WEBP"):
                    with Image.open(io.BytesIO(mp4_bytes)) as im:
                        n_fr = getattr(im, "n_frames", 1)
                        if n_fr >= 5:
                            frames, durations = [], []
                            for fi in range(n_fr):
                                im.seek(fi)
                                frames.append(im.convert("RGB").copy())
                                durations.append(int(im.info.get("duration", 95) or 95))
                            nat_size = frames[0].size
                else:
                    frames, durations, nat_size = decode_mp4_frames(mp4_bytes, num_frames=22, max_w=1200)
                if frames is not None:
                    break
            except Exception as e:
                print(f"    [INFO] MP4 fallback ({try_url.rsplit('/', 1)[-1][:26]}) for {title[:32]}: {e}", file=sys.stderr, flush=True)

    if frames is None and webp_url:
        try:
            raw_webp = fetch_bytes(webp_url, timeout=22, retries=1)
            with Image.open(io.BytesIO(raw_webp)) as im:
                n_fr = getattr(im, "n_frames", 1)
                if n_fr >= 5:
                    frames, durations = [], []
                    for fi in range(n_fr):
                        im.seek(fi)
                        frames.append(im.convert("RGB").copy())
                        durations.append(int(im.info.get("duration", 95) or 95))
                    nat_size = frames[0].size
        except Exception as e:
            print(f"    [INFO] Animated WebP fallback failed for {title[:32]}: {e}", file=sys.stderr, flush=True)

    if frames is None and len(cand.get("galleryImgs") or []) >= 5:
        built = save_design_6_refs(prefix, cand, max_webp_kb=max_webp_kb)
        return built, (1200, 750), 65.0

    if frames is None:
        raise ValueError("No valid HD MP4, animated WebP, or >=5 gallery images available")

    ref_frames, richness = pick_5_best_diverse_frames(frames)

    # Slot 1: Animated WebP + crisp static poster thumb
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if raw_webp is not None and len(raw_webp) <= max_webp_kb * 1024 and len(frames) >= 5:
        webp_dest.write_bytes(raw_webp)
    else:
        encode_animated_webp(frames, durations, webp_dest, max_kb=max_webp_kb)

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 5:
            raise ValueError("Encoded animated WebP lost frames")
    save_thumb_webp(ref_frames[0], webp_dest.stem)

    built = [
        {
            "title": f"{title} · 动态实机录屏",
            "tag": "动态录屏",
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": f"同作品实机动态演示（原生 {nat_size[0]}×{nat_size[1]} · {source}），直观呈现真实交互玩法与视觉动效。",
        }
    ]
    ref_meta = [
        ("首屏与主视觉", "作品图 1", "首屏完整构图、视觉焦点、色彩氛围与核心信息层级。"),
        ("核心场景与版式", "作品图 2", "主场景/内容区布局节奏、空间层次与 UI 信息架构。"),
        ("实机交互与玩法", "作品图 3", "核心交互状态切换、控件细节与实时反馈画面。"),
        ("光影动效与高潮", "作品图 4", "动态过渡帧、3D/光影质感或高潮实机表现。"),
        ("完整闭环与细节", "作品图 5", "完整功能/关卡闭环与细节打磨完成度参考。"),
    ]
    for slot_offset, (fr, (sub_t, tag, cap)) in enumerate(zip(ref_frames, ref_meta), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resized = resize_ref_jpg(fr, max_w=1200)
        resized.save(jpg_dest, quality=82, progressive=True, optimize=True)
        save_thumb_webp(resized, jpg_dest.stem)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built, nat_size, richness


def make_hd_showcase_webp(pil_images, out_path, w=600, h=375, max_kb=240):
    base_slides = [
        ImageOps.fit(im.convert("RGB"), (w, h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        for im in pil_images[:5]
    ]

    def zoom_frame(img, scale):
        if scale <= 1.001:
            return img
        nw, nh = int(round(w * scale)), int(round(h * scale))
        big = img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - w) // 2
        top = (nh - h) // 2
        return big.crop((left, top, left + w, top + h))

    frames, durations = [], []
    n = len(base_slides)
    for i in range(n):
        cur = base_slides[i]
        nxt = base_slides[(i + 1) % n]
        frames.append(zoom_frame(cur, 1.00)); durations.append(280)
        frames.append(zoom_frame(cur, 1.04)); durations.append(260)
        frames.append(Image.blend(zoom_frame(cur, 1.05), nxt, 0.50)); durations.append(140)

    for qual, tw in ((72, w), (64, 520), (56, 460)):
        scaled = frames if tw == w else [
            fr.resize((tw, int(round(h * tw / w))), Image.Resampling.LANCZOS) for fr in frames
        ]
        buf = io.BytesIO()
        scaled[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=scaled[1:],
            duration=durations,
            loop=0,
            quality=qual,
            method=4,
        )
        data = buf.getvalue()
        if len(data) <= max_kb * 1024 or tw == 460:
            out_path.write_bytes(data)
            return len(scaled), len(data)
    return 0, 0


def save_design_6_refs(prefix, cand, max_webp_kb=240):
    """Strict 6-image builder for Track B (High-Quality Design/3D): 1 compact animated .webp + 5 progressive HD .jpgs + 6 fast thumbs."""
    title = cand.get("title", "精选设计作品")
    source = cand.get("source", "Design Editorial")
    gallery = cand.get("galleryImgs") or []
    if len(gallery) < 5:
        raise ValueError(f"Only {len(gallery)} gallery images available (need >= 5)")

    picked_imgs = []
    seen_hashes = []
    native_anim_raw = None

    anim_candidates = [u for u in gallery if u.split("?")[0].lower().endswith((".gif", ".webp"))] if cand.get("preferNativeAnim") else []
    for aurl in anim_candidates[:2]:
        try:
            araw = fetch_bytes(aurl, timeout=16, retries=0)
            with Image.open(io.BytesIO(araw)) as aim:
                if getattr(aim, "n_frames", 1) >= 6 and aim.size[0] >= 640:
                    native_anim_raw = araw
                    break
        except Exception:
            continue

    fallback_imgs = []
    for img_url in gallery:
        if len(picked_imgs) >= 5:
            break
        try:
            raw = fetch_bytes(img_url, timeout=18, retries=0, max_bytes=12 * 1024 * 1024)
            with Image.open(io.BytesIO(raw)) as im:
                rgb = im.convert("RGB").copy()
        except Exception:
            continue

        w, h = rgb.size
        ratio = w / max(h, 1)
        if w < 800 or h < 450:
            continue
        if visual_richness_score(rgb) < 24.0:
            continue
        dh = dhash_64(rgb)
        if any(hamming(dh, prev) < 7 for prev in seen_hashes):
            continue

        if 1.00 <= ratio <= 2.35:
            seen_hashes.append(dh)
            picked_imgs.append(rgb)
        elif 0.75 <= ratio < 1.00 and len(fallback_imgs) < 3:
            fallback_imgs.append((dh, rgb))

    for dh, rgb in fallback_imgs:
        if len(picked_imgs) >= 5:
            break
        if any(hamming(dh, prev) < 7 for prev in seen_hashes):
            continue
        seen_hashes.append(dh)
        picked_imgs.append(rgb)

    if len(picked_imgs) < 5:
        raise ValueError(f"Only {len(picked_imgs)} distinct HD images downloaded (need 5)")

    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if native_anim_raw is not None:
        with Image.open(io.BytesIO(native_anim_raw)) as anim_im:
            a_frames, a_durs = [], []
            for fi in range(getattr(anim_im, "n_frames", 1)):
                anim_im.seek(fi)
                a_frames.append(anim_im.convert("RGB").copy())
                a_durs.append(int(anim_im.info.get("duration", 95) or 95))
        encode_animated_webp(a_frames, a_durs, webp_dest, max_kb=max_webp_kb)
        anim_tag = "动态转盘"
        anim_cap = f"{source} 同作品原生多帧动态展示，立体呈现三维造型与光影质感。"
    else:
        make_hd_showcase_webp(picked_imgs, webp_dest, w=600, h=375, max_kb=max_webp_kb)
        anim_tag = "动态展映"
        anim_cap = f"由同一作品 5 张 {source} 高清作品图合成的平滑推镜动态展映。"

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 6:
            raise ValueError("Design animated WebP verification failed")
    save_thumb_webp(picked_imgs[0], webp_dest.stem)

    built = [
        {
            "title": f"{title} · 动态全览展映",
            "tag": anim_tag,
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": anim_cap,
        }
    ]
    ref_labels = [
        ("主视觉英雄视角", "作品图 1", f"{source} 精选主视觉，呈现作品整体体量、比例与光影氛围。"),
        ("核心形态与立面视角", "作品图 2", "同一作品不同角度切换，展现关键造型曲线与空间构成。"),
        ("材质纹理与工艺细部", "作品图 3", "高清近景聚焦材质肌理、表面光影反射与结构接缝细节。"),
        ("空间纵深与环境关系", "作品图 4", "呈现主体与环境光影、空间尺度或内部结构的完整对话。"),
        ("多维视角与创作拆解", "作品图 5", "补充高光视角或制作拆解，构成完整 6 图研究闭环。"),
    ]
    for slot_offset, (pil_im, (sub_t, tag, cap)) in enumerate(zip(picked_imgs, ref_labels), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resized = resize_ref_jpg(pil_im, max_w=1200)
        resized.save(jpg_dest, quality=82, progressive=True, optimize=True)
        save_thumb_webp(resized, jpg_dest.stem)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built


# ==================== TRACK A: 13 CUTTING-EDGE AI WORKS (DYNAMIC MULTI-MODEL + ANTI-RESKIN) ====================
def fetch_vibefather_live_models():
    """
    Fetch vibefather.ai/models once per run to obtain:
      - live_models: ordered list of (slug, name, is_claude) newest-released first!
      - live_ranks:  dict[slug -> rank_index] so newly released models (Claude 6, GPT-7, etc.) auto-lead!
    """
    global _VF_LIVE_MODELS_CACHE
    if _VF_LIVE_MODELS_CACHE is not None:
        return _VF_LIVE_MODELS_CACHE
    models = []
    ranks = {}
    raw = fetch_text("https://vibefather.ai/models", timeout=16)
    if raw:
        unesc = raw.replace('\\"', '"')
        seen = set()
        # Only capture real LLM model entries (those with "vendor":"...") in reverse-chronological order
        for m in re.finditer(r'"slug":"([a-z0-9-]+)","name":"([^"]+)"[^}]{0,220}"vendor":"([^"]+)"', unesc):
            sl, nm, vendor = m.group(1).strip().lower(), decode_json_escapes(m.group(2).strip()), m.group(3)
            if sl in seen or not sl or len(nm) < 2:
                continue
            seen.add(sl)
            is_claude = bool(re.search(r"claude|fable|opus|sonnet|haiku|anthropic", f"{sl} {nm} {vendor}", re.I))
            ranks[sl] = len(models)
            models.append((sl, nm, is_claude))
        print(
            f"    [models] Live vibefather.ai/models order ({len(models)}): "
            + ", ".join(nm for _, nm, _ in models[:8]),
            flush=True,
        )
    _VF_LIVE_MODELS_CACHE = (models, ranks)
    return _VF_LIVE_MODELS_CACHE


def _parse_vibefather_cards_from_html(raw_html, seen_slugs, default_model_name="", default_model_family=""):
    """Extract VibeFather template cards with strict per-card slicing (zero cross-card bleed of tags/models)."""
    cards = []
    if not raw_html:
        return cards
    unesc = raw_html.replace('\\"', '"').replace('\\\\', '\\')
    matches = list(re.finditer(r'"slug":"([a-z0-9-]{4,80})","name":"([^"]+)","title":"([^"]+)","tagline":"([^"]*)"', unesc))
    for idx, m in enumerate(matches):
        slug = m.group(1)
        if slug in seen_slugs:
            continue
        next_start = matches[idx + 1].start() if idx + 1 < len(matches) else len(unesc)
        chunk = unesc[m.start():min(next_start, m.end() + 2000)]
        m_mp4 = re.search(r'"mp4":"(https://media\.vibefather\.ai/t/' + re.escape(slug) + r'/[^"]+?\.mp4)"', chunk)
        m_webp = re.search(r'"webp":"(https://media\.vibefather\.ai/t/' + re.escape(slug) + r'/[^"]+?\.webp)"', chunk)
        if not m_webp:
            m_webp = re.search(r'"(https://media\.vibefather\.ai/t/' + re.escape(slug) + r'/[^"]+?shot_desktop[^"]+?\.webp)"', chunk)
        if not (m_mp4 or m_webp):
            continue

        title = decode_json_escapes(m.group(3).strip())
        tagline = decode_json_escapes(m.group(4).strip())
        m_stack = re.search(r'"stack":"([^"]*)"', chunk)
        stack = m_stack.group(1) if m_stack else ""

        # Parse real nested "model":{"slug":"...","name":"..."} strictly inside THIS card's slice (prefer explicit /models/<slug> authority)
        m_mod_obj = re.search(r'"model":\{[^}]*"name":"([^"]{2,48})"', chunk)
        model_raw = default_model_name or (decode_json_escapes(m_mod_obj.group(1).strip()) if m_mod_obj else "")
        if not model_raw:
            m_mod_str = re.search(r'"modelName":"([^"]{2,48})"', chunk)
            model_raw = decode_json_escapes(m_mod_str.group(1).strip()) if m_mod_str else ""

        # Parse real type & style tags strictly inside THIS card's slice
        type_tags = [decode_json_escapes(x) for x in re.findall(r'"name":"([^"]{2,32})","facet":"type"', chunk)]
        effect_tags = [decode_json_escapes(x) for x in re.findall(r'"name":"([^"]{2,32})","facet":"effect"', chunk)]
        is_popular = '"popular":true' in chunk
        m_dt = re.search(r'"(?:createdAt|publishedAt|updatedAt)":"(20\d\d-\d\d-\d\d)', chunk)
        posted_at = m_dt.group(1) if m_dt else today_dash()

        blob = f"{title} {slug} {tagline} {stack} {' '.join(type_tags)} {' '.join(effect_tags)}"
        if GENERIC_AI_BAN_RE.search(blob):
            continue
        tl_set = {x.lower() for x in type_tags}
        # Reject pure slide decks, resumes, portfolios & mundane brochure sites unless elite 3D craft
        if tl_set & {"slides", "slide deck", "ppt", "resume", "resume & cv", "portfolio", "personal site"}:
            continue
        has_3d_craft = bool(ELITE_3D_CRAFT_RE.search(f"{title} {' '.join(type_tags)} {' '.join(effect_tags)}"))
        if (tl_set & {"company site", "agency", "blog", "event", "e-commerce"}) and not has_3d_craft:
            continue

        seen_slugs.add(slug)
        fam, mname = infer_model_info(model_raw, default_model_family, blob)
        cat = guess_ai_category(blob, type_tags=type_tags)
        cards.append({
            "track": "ai",
            "source": "VibeFather",
            "canonicalId": f"vf:{slug}",
            "title": title,
            "url": f"https://vibefather.ai/templates/{slug}",
            "mp4Url": m_mp4.group(1) if m_mp4 else "",
            "animatedWebp": m_webp.group(1) if m_webp else "",
            "modelFamily": fam,
            "modelName": mname,
            "category": cat,
            "popular": is_popular,
            "postedAt": posted_at,
            "hasVerbatimPrompt": True,
            "typeTags": type_tags,
            "effectTags": effect_tags,
            "priorityRank": 0 if (cat == "game" or has_3d_craft or is_popular) else (1 if m_mp4 else 2),
            "description": tagline or f"VibeFather 精选 AI 实机作品：{title}。",
        })
    return cards


RAW_TWEET_TITLE_RE = re.compile(
    r"(?:[\u3040-\u30ff\uac00-\ud7af\U0001F300-\U0001FAFF\u2600-\u27BF]|最近用|做了一堆|整活|\bhh\b|^//|^\"?claude\s+code\b|"
    r"^(?:i'?m\b|i\s+(?:just|made|built|asked|tried|used|love|hate|can'?t|had)\b|we\s+(?:just|made|built)\b|"
    r"testing\s+out\b|one\s+prompt\.|show\s+me\s+the\s+next\b|"
    r"tried\s+|always\s+|this\s+is\s+|what\s+if\s+|vibe\s+coding\b|just\s+(?:built|made|asked|tried)\b|"
    r"my\s+first\b|look\s+at\b|check\s+out\b|here'?s\s+(?:my|a)\b|so\s+much\s+fun\b|holy\s+shit\b|"
    r"(?:(?:claude\s+)?(?:opus|fable|sonnet|claude|gemini|gpt|kimi|deepseek)\s*\d[\d.]*\s*(?:is|just|built|made|created)\b)))",
    re.I,
)


def parse_vibefather_live_pages(max_pages=8):
    """Scan ONLY newest non-obsolete dedicated Claude/DeepSeek/frontier model pages FIRST (auto-tracking Opus 5.6 / Claude 6 / GPT-6.4 / DeepSeek V4.2+), then facets & latest pages."""
    results = []
    seen_slugs = set()
    live_models, _ = fetch_vibefather_live_models()

    # 1. Dedicated model pages FIRST — strictly skip obsolete generations across every vendor!
    claude_models = [(sl, nm) for sl, nm, is_c in live_models if is_c and not is_obsolete_model(nm, live_models)][:3]
    deepseek_models = [
        (sl, nm) for sl, nm, _ in live_models
        if ("deepseek" in sl or "deepseek" in nm.lower()) and not is_obsolete_model(nm, live_models)
    ][:2]
    other_newest = [
        (sl, nm) for sl, nm, is_c in live_models
        if not is_c and "deepseek" not in sl and "deepseek" not in nm.lower() and not is_obsolete_model(nm, live_models)
    ][:8]

    for sl, nm in claude_models:
        for pno in (1, 2, 3):
            u = f"https://vibefather.ai/models/{sl}" if pno == 1 else f"https://vibefather.ai/models/{sl}?page={pno}"
            raw = fetch_text(u, timeout=16)
            got = _parse_vibefather_cards_from_html(raw, seen_slugs, default_model_name=nm, default_model_family="claude")
            results.extend(got)
            if len(got) < 12:
                break
    for sl, nm in deepseek_models:
        for pno in (1, 2, 3):
            u = f"https://vibefather.ai/models/{sl}" if pno == 1 else f"https://vibefather.ai/models/{sl}?page={pno}"
            raw = fetch_text(u, timeout=16)
            got = _parse_vibefather_cards_from_html(raw, seen_slugs, default_model_name=nm, default_model_family="other")
            results.extend(got)
            if len(got) < 12:
                break
    for sl, nm in other_newest:
        for pno in (1, 2):
            u = f"https://vibefather.ai/models/{sl}" if pno == 1 else f"https://vibefather.ai/models/{sl}?page={pno}"
            raw = fetch_text(u, timeout=16)
            got = _parse_vibefather_cards_from_html(raw, seen_slugs, default_model_name=nm, default_model_family="other")
            results.extend(got)
            if len(got) < 12:
                break

    # 2. High-craft game / 3D / interactive tool facets (skip brochure landing-page lists)
    facet_urls = [
        "https://vibefather.ai/templates?type=game",
        "https://vibefather.ai/templates?type=game&page=2",
        "https://vibefather.ai/templates?type=interactive",
        "https://vibefather.ai/templates?type=tactile-ui",
        "https://vibefather.ai/templates?type=toy",
        "https://vibefather.ai/templates?type=web-app",
    ]
    for furl in facet_urls:
        raw = fetch_text(furl, timeout=16)
        results.extend(_parse_vibefather_cards_from_html(raw, seen_slugs))

    # 3. Latest template pages across all models (catches any remaining unindexed works)
    for page_num in range(1, max_pages + 1):
        url = "https://vibefather.ai/templates" if page_num == 1 else f"https://vibefather.ai/templates?page={page_num}"
        raw = fetch_text(url, timeout=16)
        results.extend(_parse_vibefather_cards_from_html(raw, seen_slugs))
        if not raw:
            break

    return results


def is_web_like_title(title, cat="", type_tags=None):
    t = (title or "").lower()
    if cat == "web":
        return True
    tl = {str(x).lower() for x in (type_tags or [])}
    if tl & {"landing page", "company site", "saas", "marketing", "e-commerce", "website", "homepage", "storefront"}:
        return True
    return bool(re.search(r"\b(?:website|landing\s+page|homepage|booking\s+page|festival\s+page|storefront|cloud\s+platform|drop\s+store|atelier)\b", t))


def is_elite_web_candidate(cand):
    """Strict gate for the AT MOST 1 allowed web work/day: must show genuine 3D/WebGL/Shader/Spatial craft (0 if none meets the bar!)."""
    blob = f"{cand.get('title', '')} {' '.join(cand.get('typeTags') or [])} {' '.join(cand.get('effectTags') or [])}"
    if not ELITE_3D_CRAFT_RE.search(blob):
        return False
    # Block mundane retail/hospitality/booking/SaaS/finance themes even if labeled 3D
    if re.search(
        r"\b(?:winery|vineyard|ski\s+resort|booking|scheduler|job\s+board|recipe|podcast|ticketing|hotel|restaurant|"
        r"cafe|shop|store|agency|directory|saas|cloud\s+platform|database|finance|wealth|cap\s+table|specimen|atelier)\b",
        blob,
        re.I,
    ):
        return False
    return True


def discover_ai_candidates(seen_urls, seen_titles, live_model_ranks=None):
    candidates = []
    added = set()
    live_models, live_ranks_fetched = fetch_vibefather_live_models()
    if live_model_ranks is None:
        live_model_ranks = live_ranks_fetched

    def push(c):
        ukeys = canonical_url_keys(c.get("url"))
        if c.get("canonicalId"):
            ukeys.append(c["canonicalId"].lower())
        raw_title = (c.get("title") or "").strip()
        t = raw_title.lower()
        if not ukeys or not raw_title or not (c.get("mp4Url") or c.get("animatedWebp") or len(c.get("galleryImgs") or []) >= 5):
            return
        if len(raw_title) > 84 or RAW_TWEET_TITLE_RE.search(raw_title):
            return
        if any(k in seen_urls or k in added for k in ukeys) or t in seen_titles:
            return
        # Hard-reject obsolete previous-generation models (Opus 5.5, Sonnet 5.5, GPT-6.2/6.1, Gemini 4 Argon, old Kimi K3.1, GLM-5.3)
        if is_obsolete_model(c.get("modelName", ""), live_models):
            return
        full_text = f"{raw_title} {c.get('description','')}"
        if GENERIC_AI_BAN_RE.search(full_text) or VIDEO_GEN_BAN_RE.search(full_text):
            return
        arch = classify_archetype(raw_title, c.get("description", ""), c.get("typeTags") or [], c.get("category", ""))
        if arch in ("launch_promo", "resume_cv", "slide_deck", "portfolio", "dev_console", "dashboard_saas", "ecommerce_shop", "agency_landing"):
            return

        # Strict web quality gate: ANY website/SaaS/landing page MUST pass elite 3D/Shader bar and share the hard web <= 1 cap!
        if is_web_like_title(raw_title, c.get("category", ""), c.get("typeTags")):
            if not is_elite_web_candidate(c):
                return
            c["category"] = "web"

        craft_blob = f"{raw_title} {c.get('description', '')} {' '.join(c.get('typeTags') or [])} {' '.join(c.get('effectTags') or [])}"
        src_name = str(c.get("source") or "")
        is_x_viral = src_name.startswith("Skillry-") or src_name == "Fable5.2-Showcase"
        is_curated_viral = is_x_viral or src_name in ("Three.js Showcase", "Codrops 3D")
        has_3d_craft = bool(ELITE_3D_CRAFT_RE.search(craft_blob)) or is_curated_viral
        # VibeFather non-game templates MUST have genuine visual/3D/Shader/Audio/Physics craft — NEVER mundane CRUD/UI screens!
        if src_name == "VibeFather" and c.get("category") != "game" and not ELITE_3D_CRAFT_RE.search(craft_blob):
            return
        has_workflow_tools = bool(re.search(
            r"blender\s*mcp|three\.?js|webgl|webgpu|glsl|shader|ray\s*trac|pbr|kinematic|synth|audio|physics|procedural|cad|configurator",
            craft_blob,
            re.I,
        ))
        c["archetype"] = arch
        c["titleTokens"] = title_tokens(raw_title)
        c["conceptTokens"] = concept_tokens(raw_title, c.get("description", ""))
        c["slotGroup"] = model_slot_group(c.get("modelName", ""), c.get("modelFamily", ""))
        c["has3dCraft"] = has_3d_craft

        fresh = model_freshness_score(c.get("modelName", ""), live_model_ranks, c.get("postedAt", ""))
        quality_bonus = (
            (16.0 if has_3d_craft else 0.0)
            + (38.0 if is_x_viral else (24.0 if is_curated_viral else 0.0))
            + (12.0 if c.get("category") == "game" else 0.0)
            + (8.0 if has_workflow_tools else 0.0)
            + (8.0 if c.get("popular") else 0.0)
            + (6.0 if c.get("hasVerbatimPrompt") else 0.0)
            + (4.0 if c.get("mp4Url") else 0.0)
            + (4.0 if c.get("demoUrl") else 0.0)
        )
        c["rankScore"] = fresh + quality_bonus
        for k in ukeys:
            added.add(k)
        candidates.append(c)

    # 1. Dynamic Multi-Model Curated Skillry.dev X-Viral Discovery (Claude Opus 5.6 144+ interactive X works, GPT-6.3 Astra, future Claude 6 / GPT-6.4!)
    skillry_all = fetch_skillry_all_catalogs(discover_all_routes=True)
    sk_pushed = 0
    for rec in skillry_all.values():
        cat_raw = (rec.get("category") or "").lower()
        if cat_raw in ("promo", "commercial", "ad", "motion", "film", "video", "animation", "music-video", "trailer", "short-film", "cinematic", "explainer"):
            continue
        cls_blob = f"{rec['title']} {rec.get('titleZh','')} {rec.get('postText','')[:160]} {' '.join(rec.get('techTags') or [])}"
        if VIDEO_GEN_BAN_RE.search(cls_blob):
            continue
        if cat_raw == "game":
            cat = "game"
        elif cat_raw == "3d" and not re.search(
            r"\b(?:game|fps|shooter|rpg|racing|playable|simulator|arcade|puzzle|platformer|website|landing|app|dashboard|configurator|editor|synth)\b",
            cls_blob,
            re.I,
        ):
            cat = "design"
        else:
            cat = guess_ai_category(cls_blob, cat_raw, type_tags=rec.get("techTags"))
        route = rec.get("route", "fable5-2")
        src_label = "Fable5.2-Showcase" if route == "fable5-2" else f"Skillry-{rec['modelName']}"
        cid = f"f52:{rec['slug']}" if route == "fable5-2" else f"skillry:{rec['slug']}"
        desc = (
            f"{rec['titleZh']}。{clean_plain_text(rec.get('postText') or rec.get('promptText') or '', 150)}"
            if rec.get("titleZh")
            else clean_plain_text(rec.get("postText") or rec.get("promptText") or f"{rec['modelName']} 前沿实机作品。", 180)
        )
        before = len(candidates)
        push({
            "track": "ai",
            "source": src_label,
            "canonicalId": cid,
            "title": rec["title"],
            "url": rec["pageUrl"],
            "mp4Url": rec["mp4Url"],
            "previewMp4Url": rec.get("previewMp4Url", ""),
            "animatedWebp": "",
            "modelFamily": rec["modelFamily"],
            "modelName": rec["modelName"],
            "category": cat if cat in AI_CATEGORIES else "design",
            "postedAt": rec.get("postedAt", ""),
            "hasVerbatimPrompt": bool(rec.get("promptText")),
            "demoUrl": rec.get("demoUrl", ""),
            "typeTags": rec.get("techTags") or [],
            "description": desc,
        })
        if len(candidates) > before:
            sk_pushed += 1
    print(f"    [scan] skillry.dev dynamic multi-model pool -> {sk_pushed} unseen elite candidates", flush=True)

    # 2. VibeFather Live Catalog (pages 1-8 + game/3D/interactive facets + ALL Claude + ALL DeepSeek + top 6 other frontier models)
    vf_live = parse_vibefather_live_pages(max_pages=8)
    vf_pushed = 0
    for c in vf_live:
        before = len(candidates)
        push(c)
        if len(candidates) > before:
            vf_pushed += 1
    print(f"    [scan] vibefather.ai multi-model live catalog -> {vf_pushed} unseen elite candidates (raw={len(vf_live)})", flush=True)

    # 3. GitHub Global Real-Time High-Star AI 3D / Game / MCP Workflow Showcase (Claude Fable 5.2+ / DeepSeek 1214+ / GPT-6.3 & WebGPU)
    gh_cands = discover_github_ai_3d_candidates(seen_urls, seen_titles)
    gh_pushed = 0
    for c in gh_cands:
        before = len(candidates)
        push(c)
        if len(candidates) > before:
            gh_pushed += 1
    print(f"    [scan] github.com global AI 3D/game live radar -> {gh_pushed} unseen elite candidates (raw={len(gh_cands)})", flush=True)

    # 4. Three.js Discourse Showcase (Global top WebGPU / Three.js 3D front-end & 3D games — continuous daily stream!)
    tjs_cands = discover_threejs_showcase_candidates(seen_urls, seen_titles)
    tjs_pushed = 0
    for c in tjs_cands:
        before = len(candidates)
        push(c)
        if len(candidates) > before:
            tjs_pushed += 1
    print(f"    [scan] discourse.threejs.org 3D showcase -> {tjs_pushed} unseen elite candidates (raw={len(tjs_cands)})", flush=True)

    # 5. Codrops 3D / WebGL / Shader Daily Feed (Global 3D front-end aesthetic ceiling)
    cd_cands = discover_codrops_3d_candidates(seen_urls, seen_titles)
    cd_pushed = 0
    for c in cd_cands:
        before = len(candidates)
        push(c)
        if len(candidates) > before:
            cd_pushed += 1
    print(f"    [scan] tympanus.net/codrops 3D daily feed -> {cd_pushed} unseen elite candidates (raw={len(cd_cands)})", flush=True)

    return candidates


GH_NON_VISUAL_REPO_RE = re.compile(
    r"(?:awesome[- ]|curated\s+list|plugin\s+market|harness|benchmark|cookbook|interview|"
    r"cheatsheet|roadmap|free[- ]?api|proxy|wrapper|sdk[- ]only|cli[- ]only|mirror|dataset|papers|"
    r"chat[- ]?(?:app|client|bot|ui)|ollama|open[- ]?webui|webui|rag[- ]?(?:kit|app|server|pipeline)|"
    r"agentic\s+workflow|llmops|ai\s+agent\s+(?:framework|think)|inference\s+engine|llm\s+client|"
    r"control\s+plane|software\s+engineering|manage\s+agents|orchestrat|agent\s+manager|coding\s+agent|"
    r"autonomous\s+software|dispatch|remotion|text[- ]to[- ]video|video\s+generat|menu\s+bar|coding\s+quota|usage\s+monitor|"
    r"sunshine|moonlight|game\s+streaming|remote\s+desktop)",
    re.I,
)


def fetch_github_api_json(url, timeout=14):
    hdrs = {
        "User-Agent": UA_BOT,
        "Accept": "application/vnd.github+json",
        "Accept-Encoding": "gzip",
    }
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if tok:
        hdrs["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding", "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as e:
        print(f"    [WARN] GitHub API failed: {url[:80]} -> {e}", file=sys.stderr, flush=True)
        return {}


def _extract_github_readme_media(readme_txt, full_name, branch):
    """Extract real demo MP4/GIF/user-attachment video OR >=5 HD project screenshots from a GitHub README."""
    if not readme_txt:
        return "", "", []
    raw_base = f"https://raw.githubusercontent.com/{full_name}/{branch}/"

    def resolve_url(u):
        u = (u or "").strip().strip("<>\"'()")
        if not u or u.startswith("#") or u.startswith("mailto:") or u.startswith("data:"):
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http://") or u.startswith("https://"):
            if "github.com/" in u and "/blob/" in u:
                u = u.replace("https://github.com/", "https://raw.githubusercontent.com/").replace("/blob/", "/")
            return u
        return raw_base + u.lstrip("./")

    # 1. Explicit videos / GitHub user-attachments / animated GIFs
    mp4_url = ""
    gif_url = ""
    vid_matches = re.findall(r'https://github\.com/user-attachments/assets/[0-9a-f-]{24,42}', readme_txt, re.I)
    vid_matches += re.findall(r'(?:src|href)=["\']([^"\']+\.(?:mp4|webm|mov|gif)(?:\?[^"\']*)?)["\']', readme_txt, re.I)
    vid_matches += re.findall(r'!\[[^\]]*\]\(([^)]+\.(?:gif|webp)(?:\?[^)]*)?)\)', readme_txt, re.I)
    for vu in vid_matches:
        ru = resolve_url(vu)
        if not ru or BAD_IMG_RE.search(ru) or re.search(r"shields\.io|badge|star-history|contrib\.rocks|buymeacoffee|sponsor", ru, re.I):
            continue
        low = ru.split("?")[0].lower()
        if low.endswith((".mp4", ".webm", ".mov")) or "user-attachments/assets/" in low:
            if not mp4_url:
                mp4_url = ru
        elif low.endswith((".gif", ".webp")):
            if not gif_url:
                gif_url = ru

    # 2. High-res screenshots embedded in README
    img_matches = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', readme_txt)
    img_matches += re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', readme_txt, re.I)
    gallery = []
    seen_img = set()
    for iu in img_matches:
        ru = resolve_url(iu)
        if not ru or ru in seen_img:
            continue
        if BAD_IMG_RE.search(ru) or re.search(r"shields\.io|img\.shields|badge|star-history|contrib\.rocks|opencollective|patreon|ko-fi|buymeacoffee|github-readme-stats|api\.star-history|\.svg(?:$|\?)", ru, re.I):
            continue
        low = ru.split("?")[0].lower()
        if low.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")) or "user-attachments/assets/" in low:
            seen_img.add(ru)
            gallery.append(ru)
    return mp4_url, gif_url, gallery[:14]


def discover_github_ai_3d_candidates(seen_urls, seen_titles):
    """Real-time global GitHub Search for high-star latest Claude/MCP, DeepSeek 1214+, and WebGPU/Three.js 3D & game projects with real demo media."""
    out = []
    seen_repos = set()
    live_claude_name = get_current_live_claude_flagship()
    queries = [
        # 1. Latest Claude (Fable 5.2 today; Opus 5.6 / Claude 6+ automatically!) / Blender & Godot MCP / Three.js 3D & Game showcases
        ("claude", live_claude_name, "stars", 'claude (threejs OR webgl OR "blender mcp" OR "godot mcp" OR shader OR "3d game") stars:>25'),
        ("claude", live_claude_name, "updated", '"claude" (threejs OR webgpu OR "3d game" OR "blender mcp" OR shader) stars:>12 pushed:>2026-06-01'),
        # 2. Latest DeepSeek (1214 / V4.1+ / future V4.2+) 3D, Game, Shader & Interactive visual showcases
        ("deepseek", "DeepSeek V4.1 Flash (1214)", "updated", 'deepseek (threejs OR webgl OR 3d OR game OR shader OR physics) stars:>12'),
        ("deepseek", "DeepSeek V4.1 Flash (1214)", "stars", 'deepseek (game OR 3d OR threejs OR webgl OR canvas OR simulator) stars:>20'),
        # 3. Global frontier WebGPU / Three.js / GPT-6.3+ 3D games & engines
        ("other", "WebGPU / Three.js 3D", "updated", '(threejs OR webgpu) (game OR shader OR raytracing OR physics) stars:>80 pushed:>2026-06-01'),
    ]

    for grp, default_model, sort_mode, q in queries:
        api_url = f"https://api.github.com/search/repositories?sort={sort_mode}&per_page=10&q={urllib.parse.quote(q)}"
        data = fetch_github_api_json(api_url, timeout=14)
        repos = data.get("items") or []
        checked = 0
        for repo in repos:
            if checked >= 7:
                break
            fn = repo.get("full_name") or ""
            html_url = repo.get("html_url") or ""
            desc = (repo.get("description") or "").strip()
            topics = repo.get("topics") or []
            stars = int(repo.get("stargazers_count") or 0)
            if not fn or fn in seen_repos:
                continue
            if any(k in seen_urls for k in canonical_url_keys(html_url)):
                continue
            blob = f"{fn} {desc} {' '.join(topics)}"
            if GH_NON_VISUAL_REPO_RE.search(blob) or GENERIC_AI_BAN_RE.search(blob) or VIDEO_GEN_BAN_RE.search(blob):
                continue
            # Require genuine 3D / WebGL / Shader / Blender / Game craft signal (block generic SaaS/RAG/dispatch repos)
            if not ELITE_3D_CRAFT_RE.search(blob):
                continue
            seen_repos.add(fn)
            checked += 1
            branch = repo.get("default_branch") or "main"
            readme = fetch_text(f"https://raw.githubusercontent.com/{fn}/{branch}/README.md", timeout=10)
            if not readme:
                readme = fetch_text(f"https://raw.githubusercontent.com/{fn}/{branch}/readme.md", timeout=8)
            if not readme:
                continue
            mp4_u, gif_u, gal = _extract_github_readme_media(readme, fn, branch)
            if not (mp4_u or gif_u or len(gal) >= 5):
                continue

            repo_name = (repo.get("name") or fn.split("/")[-1]).replace("-", " ").replace("_", " ").strip()
            pretty_title = f"{repo_name}: {desc[:48]}" if desc and len(repo_name) < 22 else (desc[:72] if len(desc) >= 16 else repo_name)
            pretty_title = re.sub(r"\s+", " ", pretty_title).strip(" -:|,")
            if len(pretty_title) > 78:
                pretty_title = pretty_title[:78].rsplit(" ", 1)[0].strip(" -:|,")

            # Infer real model name if README/desc explicitly names a newer Claude 5.6 / GPT-6.3 / DeepSeek V4.2
            fam, mname = infer_model_info("", "claude" if grp == "claude" else "other", f"{desc} {readme[:600]}")
            if grp == "claude":
                fam = "claude"
                if mname in ("Claude Series", "Multi-Model AI") or is_obsolete_model(mname) or ("claude" not in mname.lower() and "fable" not in mname.lower()):
                    mname = default_model
            elif grp == "deepseek":
                fam = "other"
                if "deepseek" not in mname.lower() or is_obsolete_model(mname):
                    mname = default_model
            else:
                if mname in ("Multi-Model AI", "Claude Series") or is_obsolete_model(mname):
                    mname = default_model

            cat = guess_ai_category(f"{pretty_title} {desc} {' '.join(topics)}", type_tags=topics)
            if cat == "web" and not ELITE_3D_CRAFT_RE.search(f"{pretty_title} {desc}"):
                cat = "design"
            pushed_at = (repo.get("pushed_at") or today_dash())[:10]
            demo_url = (repo.get("homepage") or "").strip()
            out.append({
                "track": "ai",
                "source": f"GitHub ★{stars}",
                "canonicalId": f"gh:{fn.lower()}",
                "title": pretty_title,
                "url": html_url,
                "mp4Url": mp4_u,
                "animatedWebp": gif_u,
                "galleryImgs": gal,
                "preferNativeAnim": True,
                "modelFamily": fam,
                "modelName": mname,
                "category": cat if cat in AI_CATEGORIES else "design",
                "popular": stars >= 100,
                "postedAt": pushed_at,
                "hasVerbatimPrompt": True,
                "demoUrl": demo_url if demo_url.startswith("http") else "",
                "typeTags": topics[:6],
                "description": f"GitHub 高星开源实机项目（★{stars} · {fn}）：{desc[:150]}",
            })
        time.sleep(0.25)
    return out


def discover_threejs_showcase_candidates(seen_urls, seen_titles):
    """Continuous global stream of elite WebGPU / Three.js 3D front-end & 3D game showcases from discourse.threejs.org."""
    out = []
    topics_all = {}
    for ep in (
        "https://discourse.threejs.org/c/showcase/7.json?order=likes&period=monthly",
        "https://discourse.threejs.org/c/showcase/7.json?order=likes&period=quarterly",
        "https://discourse.threejs.org/c/showcase/7.json?order=likes&period=yearly",
        "https://discourse.threejs.org/c/showcase/7.json",
    ):
        d = fetch_json(ep, timeout=14)
        for t in d.get("topic_list", {}).get("topics", []):
            tid = t.get("id")
            if tid and (t.get("like_count") or 0) >= 15 and tid not in topics_all:
                topics_all[tid] = t

    sorted_topics = sorted(topics_all.values(), key=lambda x: -(x.get("like_count") or 0))
    checked = 0
    for t in sorted_topics:
        if checked >= 10:
            break
        tid = t.get("id")
        raw_title = re.sub(r":[a-z0-9_+-]+:", "", (t.get("title") or "")).strip()
        if not raw_title or len(raw_title) < 6 or not is_single_work_title(raw_title):
            continue
        created_pre = (t.get("created_at") or "")[:10]
        if created_pre and created_pre < "2025-01-01":
            continue
        url = f"https://discourse.threejs.org/t/{t.get('slug', 'showcase')}/{tid}"
        if any(k in seen_urls for k in canonical_url_keys(url)) or raw_title.lower() in seen_titles:
            continue
        if GENERIC_AI_BAN_RE.search(raw_title):
            continue
        checked += 1
        td = fetch_json(f"https://discourse.threejs.org/t/{tid}.json", timeout=14)
        posts = (td.get("post_stream") or {}).get("posts") or []
        if not posts:
            continue
        cooked = posts[0].get("cooked") or ""
        mp4s = re.findall(r'https?://[^"\'\s<>]+?\.mp4', cooked, re.I)
        raw_imgs = re.findall(
            r'https://canada1\.discourse-cdn\.com/[^"\'\s<>]+?\.(?:jpg|jpeg|png|webp|gif)',
            cooked,
            re.I,
        )
        # Deduplicate optimized vs original by hash stem
        by_hash = {}
        ordered_h = []
        for iu in raw_imgs:
            if BAD_IMG_RE.search(iu) or "/user_avatar/" in iu or "/emoji/" in iu:
                continue
            m_h = re.search(r"/([0-9a-f]{20,40})", iu, re.I)
            hk = m_h.group(1).lower() if m_h else iu.rsplit("/", 1)[-1].lower()
            is_orig = "/original/" in iu
            if hk not in by_hash or (is_orig and "/original/" not in by_hash[hk]):
                if hk not in by_hash:
                    ordered_h.append(hk)
                by_hash[hk] = iu
        gallery = [by_hash[h] for h in ordered_h]
        if not mp4s and len(gallery) < 5:
            continue

        likes = int(t.get("like_count") or 0)
        views = int(t.get("views") or 0)
        desc = clean_plain_text(cooked, 175)
        cat = guess_ai_category(f"{raw_title} {desc}")
        if cat == "web" and not ELITE_3D_CRAFT_RE.search(f"{raw_title} {desc}"):
            cat = "design"
        created = (t.get("created_at") or today_dash())[:10]
        m_demo = re.search(r'href="(https?://(?!(?:discourse\.threejs|canada1\.discourse-cdn|twitter|x\.com))[^"]+)"', cooked, re.I)
        out.append({
            "track": "ai",
            "source": "Three.js Showcase",
            "canonicalId": f"threejs:{tid}",
            "title": raw_title[:78],
            "url": url,
            "mp4Url": mp4s[0] if mp4s else "",
            "animatedWebp": "",
            "galleryImgs": gallery[:14],
            "preferNativeAnim": True,
            "modelFamily": "other",
            "modelName": "WebGPU / Three.js 3D",
            "category": cat if cat in AI_CATEGORIES else "design",
            "popular": likes >= 40,
            "postedAt": created,
            "hasVerbatimPrompt": True,
            "demoUrl": m_demo.group(1) if m_demo else "",
            "typeTags": ["Three.js", "WebGL", "3D", f"{likes} Likes"],
            "description": desc or f"Three.js 全球社区高赞 3D 实机作品（{likes} 赞 · {views} 浏览）。",
        })
        time.sleep(0.15)
    return out


def discover_codrops_3d_candidates(seen_urls, seen_titles):
    """Global 3D front-end aesthetic ceiling from tympanus.net/codrops/feed/ (strictly 3D/WebGL/Shader tutorials & demos)."""
    out = []
    raw_xml = fetch_text("https://tympanus.net/codrops/feed/", timeout=14)
    if not raw_xml:
        return out
    try:
        root = ET.fromstring(raw_xml)
    except Exception:
        return out
    checked = 0
    for item in root.findall(".//item")[:10]:
        if checked >= 4:
            break
        title = clean_plain_text(item.findtext("title"), 82)
        link = (item.findtext("link") or "").strip()
        desc = clean_plain_text(item.findtext("description") or "", 180)
        if not link or not title or not is_single_work_title(title):
            continue
        if re.search(r"\b(?:interview|collective\s*#|roundup|inspiration|on\s+memory|case\s+study\s*:|meet\s+the)\b", f"{title} {desc}", re.I):
            continue
        if any(k in seen_urls for k in canonical_url_keys(link)) or title.lower() in seen_titles:
            continue
        if not ELITE_3D_CRAFT_RE.search(f"{title} {desc}"):
            continue
        checked += 1
        page = fetch_text(link, timeout=14)
        if not page:
            continue
        mp4s = [u for u in sorted(set(re.findall(r'https://[^"\'\s<>]+?\.mp4', page, re.I))) if "ad" not in u.lower()]
        imgs = [
            u for u in list(dict.fromkeys(re.findall(r'https://[^"\'\s<>]+?/wp-content/uploads/[^"\'\s<>]+?\.(?:jpg|jpeg|png|webp)', page, re.I)))
            if not BAD_IMG_RE.search(u) and not re.search(r"-\d{2,3}x\d{2,3}\.", u)
        ]
        if not mp4s and len(imgs) < 5:
            continue
        cat = "design" if not re.search(r"\b(?:game|playable)\b", f"{title} {desc}", re.I) else "game"
        out.append({
            "track": "ai",
            "source": "Codrops 3D",
            "canonicalId": f"codrops:{link.rstrip('/').rsplit('/', 1)[-1].lower()}",
            "title": title,
            "url": link,
            "mp4Url": mp4s[0] if mp4s else "",
            "animatedWebp": "",
            "galleryImgs": imgs[:14],
            "preferNativeAnim": True,
            "modelFamily": "other",
            "modelName": "WebGL / Three.js 3D",
            "category": cat,
            "popular": True,
            "postedAt": today_dash(),
            "hasVerbatimPrompt": True,
            "demoUrl": "",
            "typeTags": ["Codrops", "WebGL", "3D", "Shader"],
            "description": desc or f"Codrops 全球顶级 3D 前端实战作品与源码拆解：{title}。",
        })
    return out


def select_balanced_ai(candidates, quota, recent_7d_arch=None, recent_150_tokens=None):
    """
    3-Track Frontier Multi-Model Selector:
      - Latest Claude >= 6 stunning works (Fable 5.2 / Claude 5.6 / Opus 5.5 / future Claude)
      - Latest DeepSeek = 2 stunning works (DeepSeek V4.1 Flash 1214 / future DeepSeek — zero plastic filler)
      - Other Frontier Leaders = 5 works (GPT-6.3 Astra / MiniMax M4 / GLM-5.4 / Gemini 4 / Kimi K3.1 / future)
      - HARD WEB CAP: AT MOST 1 elite 3D website/day (0 if none meets the elite aesthetic bar!)
      - High-craft 3D frontend & genuine playable AI games prioritized first, strict anti-reskin locked.
    """
    recent_7d_arch = dict(recent_7d_arch or {})
    recent_150_tokens = list(recent_150_tokens or [])
    slot_groups = ("claude", "deepseek", "other")
    buckets = {
        (cat, grp): []
        for cat in AI_CATEGORIES
        for grp in slot_groups
    }
    for c in sorted(candidates, key=lambda x: -(x.get("rankScore") or 0.0)):
        cat = c.get("category", "design")
        if cat not in AI_CATEGORIES:
            cat = "design"
        grp = c.get("slotGroup") or model_slot_group(c.get("modelName", ""), c.get("modelFamily", ""))
        buckets[(cat, grp)].append(c)

    today_archs = set()
    today_title_tokens = []
    today_concept_tokens = []
    other_model_counts = {}
    web_picked = [0]

    live_models, _ = fetch_vibefather_live_models()

    def is_flagship_claude(c):
        return is_dynamic_claude_flagship(str(c.get("modelName") or ""), live_models)

    def pop_diverse(pool, grp, strict=True, allow_web=False, flagship_only=False):
        for idx, c in enumerate(pool):
            if flagship_only and grp == "claude" and not is_flagship_claude(c):
                continue
            if c.get("category") == "web":
                if not allow_web or web_picked[0] >= 1 or not is_elite_web_candidate(c):
                    continue
            # DeepSeek slots must also be genuinely stunning (3D / Game / high-craft score), never plastic filler
            if grp == "deepseek" and strict and not c.get("has3dCraft") and c.get("category") != "game":
                continue
            arch = c.get("archetype") or classify_archetype(c.get("title", ""), c.get("description", ""), c.get("typeTags") or [], c.get("category", ""))
            t_toks = c.get("titleTokens") or title_tokens(c.get("title", ""))
            c_toks = c.get("conceptTokens") or concept_tokens(c.get("title", ""), c.get("description", ""))
            mname = (c.get("modelName") or "").lower()
            if grp == "other":
                # Allow up to 4 for the brand-new #1 frontier flagship (e.g. GPT-6.3 Astra / future GPT-6.4+) so top curated aesthetic works shine
                is_flagship_other = bool(re.search(r"gpt-?6\.[3-9]|gpt-?[7-9]", mname))
                other_cap = (4 if is_flagship_other else 2) if strict else 5
                if other_model_counts.get(mname, 0) >= other_cap:
                    continue
            reason = is_reskin_duplicate(
                arch,
                t_toks,
                c_toks,
                recent_7d_arch,
                recent_150_tokens,
                today_archs,
                today_title_tokens,
                today_concept_tokens,
                strict=strict,
            )
            if reason:
                continue
            picked = pool.pop(idx)
            if not arch.startswith("unique:"):
                today_archs.add(arch)
                recent_7d_arch[arch] = recent_7d_arch.get(arch, 0) + 1
            today_title_tokens.append(t_toks)
            today_concept_tokens.append(c_toks)
            if grp == "other":
                other_model_counts[mname] = other_model_counts.get(mname, 0) + 1
            if picked.get("category") == "web":
                web_picked[0] += 1
            return picked
        return None

    non_web_cats = ("game", "design", "app", "product")

    def pop_best(want_cat, want_grp):
        alt_grps = [g for g in ("claude", "other", "deepseek") if g != want_grp]
        if want_cat == "web":
            # Only pick an ELITE 3D web if one exists & web_picked < 1; otherwise immediately promote to 3D design/game/app!
            phases = [
                ([("web", want_grp), ("web", "other"), ("web", "claude")], True, True, False),
                ([(fc, want_grp) for fc in ("design", "game", "product", "app")], True, False, False),
                ([(fc, want_grp) for fc in ("design", "game", "product", "app")], False, False, False),
                ([(fc, g) for g in alt_grps for fc in ("design", "game", "product", "app")], True, False, False),
                ([(fc, g) for g in alt_grps for fc in ("design", "game", "product", "app")], False, False, False),
            ]
        elif want_grp == "claude":
            # Claude slots ALWAYS exhaust flagship Claude Fable 5.2 / future Claude 5.6+ across all non-web categories FIRST,
            # before gracefully falling back to Claude Opus 5.5 / Sonnet 5.5 so Fable 5.2+ dominates the >=6 Claude quota!
            other_non_web = [fc for fc in non_web_cats if fc != want_cat]
            phases = [
                ([(want_cat, "claude")], True, False, True),
                ([(fc, "claude") for fc in other_non_web], True, False, True),
                ([(want_cat, "claude"), *[(fc, "claude") for fc in other_non_web]], False, False, True),
                ([(want_cat, "claude")], True, False, False),
                ([(fc, "claude") for fc in other_non_web], True, False, False),
                ([(want_cat, "claude"), *[(fc, "claude") for fc in other_non_web]], False, False, False),
                ([("game", "other"), ("design", "other"), ("game", "deepseek")], True, False, False),
                ([(fc, g) for g in alt_grps for fc in non_web_cats], False, False, False),
            ]
        elif want_grp == "deepseek":
            # DeepSeek 2 slots: strictly visual 3D/game works first across all non-web categories, zero plastic filler!
            other_non_web = [fc for fc in non_web_cats if fc != want_cat]
            phases = [
                ([(want_cat, "deepseek")], True, False, False),
                ([(fc, "deepseek") for fc in other_non_web], True, False, False),
                ([(want_cat, "deepseek"), *[(fc, "deepseek") for fc in other_non_web]], False, False, False),
                ([("game", "other"), ("design", "other"), ("game", "claude"), ("design", "claude")], True, False, False),
                ([(fc, g) for g in alt_grps for fc in non_web_cats], False, False, False),
            ]
        elif want_cat == "game":
            phases = [
                ([("game", "other")], True, False, False),
                ([("game", "other")], False, False, False),
                ([("game", "claude")], True, False, True),
                ([("game", "claude"), ("game", "deepseek")], True, False, False),
                ([(fc, "other") for fc in ("design", "app", "product")], True, False, False),
                ([(fc, "other") for fc in ("design", "app", "product")], False, False, False),
                ([(fc, g) for g in ("claude", "deepseek") for fc in non_web_cats], False, False, False),
            ]
        else:
            other_non_web = [fc for fc in non_web_cats if fc != want_cat]
            phases = [
                ([(want_cat, want_grp)], True, False, False),
                ([(want_cat, want_grp)], False, False, False),
                ([(fc, want_grp) for fc in other_non_web], True, False, False),
                ([(fc, want_grp) for fc in other_non_web], False, False, False),
                ([(want_cat, g) for g in alt_grps], True, False, False),
                ([(fc, g) for g in alt_grps for fc in other_non_web], True, False, False),
                ([(fc, g) for g in alt_grps for fc in non_web_cats], False, False, False),
            ]
        for pairs, strict, allow_web, flagship_only in phases:
            for c_cat, c_grp in pairs:
                hit = pop_diverse(
                    buckets[(c_cat, c_grp)],
                    c_grp,
                    strict=strict,
                    allow_web=allow_web,
                    flagship_only=flagship_only,
                )
                if hit is not None:
                    return hit
        return None

    selected = []
    target_buf = max(quota * 3, 45)
    for i in range(target_buf):
        want_cat = AI_SLOT_CATEGORY_PLAN[i % len(AI_SLOT_CATEGORY_PLAN)]
        want_grp = AI_SLOT_FAMILY_PLAN[i % len(AI_SLOT_FAMILY_PLAN)]
        item = pop_best(want_cat, want_grp)
        if item is None:
            break
        selected.append(item)

    # Append a deep prioritized reserve tail so download/anti-reskin skips in ingest_track()
    # NEVER starve the 6 Claude / 2 DeepSeek / 5 Other quotas or leave total < 15!
    leftovers = []
    for (c_cat, c_grp), pool in buckets.items():
        if c_cat == "web":
            leftovers.extend([x for x in pool if is_elite_web_candidate(x)])
        else:
            leftovers.extend(pool)
    leftovers.sort(
        key=lambda x: (
            0 if is_flagship_claude(x) else (1 if (x.get("slotGroup") == "claude") else (2 if (x.get("slotGroup") == "deepseek") else 3)),
            -(x.get("rankScore") or 0.0),
        )
    )
    selected.extend(leftovers[:120])
    return selected


# ==================== TRACK B: 2 HIGH-QUALITY WORLD DESIGN & 3D WORKS / DAY ====================
def extract_rss_hd_images(xml_item):
    blob = html.unescape(" ".join(el.text or "" for el in xml_item.iter()))
    raw_urls = re.findall(r'https?://[^\s"\'<>]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s"\'<>]*)?', blob, re.I)
    dedup = []
    seen_stems = set()
    for u in raw_urls:
        u = u.rstrip(").,;")
        if BAD_IMG_RE.search(u):
            continue
        clean = u.split("?")[0]
        if PLAN_HINT_RE.search(clean):
            continue
        m_dim = re.search(r"-(\d+)x(\d+)\.[a-z]+$", clean, re.I)
        if m_dim and (int(m_dim.group(1)) < 800 or int(m_dim.group(2)) < 450):
            continue
        stem = re.sub(r"-\d+x\d+(?=\.[a-z]+$)", "", clean, flags=re.I).lower()
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        dedup.append(u)
    return dedup


def is_single_work_title(title):
    if not title or len(title.strip()) < 4:
        return False
    return not bool(LISTICLE_RE.search(title.strip()))


def classify_blender_topic(title, tags):
    tag_strs = [t.get("name", "") if isinstance(t, dict) else str(t) for t in (tags or [])]
    blob = f"{title} {' '.join(tag_strs)}".lower()
    if re.search(r"\b(?:archviz|architecture|house|villa|apartment|building|interior|museum|pavilion|cathedral)\b", blob):
        return "architecture", ""
    if re.search(
        r"\b(?:product|speaker|phone|iphone|watch|car|porsche|ferrari|vehicle|automotive|camera|leica|cnc|lathe|"
        r"machine|robot|headphone|chair|furniture|bottle|perfume|sneaker|industrial|packaging|gadget|keyboard|"
        r"amiga|computer|walkman|console|nintendo|synth|motorcycle|bike|aircraft)\b",
        blob,
    ):
        sub = (
            "phone" if re.search(r"\b(?:phone|iphone|headphone|speaker|gadget|amiga|computer|walkman|console)\b", blob) else
            "car" if re.search(r"\b(?:car|porsche|ferrari|vehicle|automotive|motorcycle|bike)\b", blob) else
            "cnc" if re.search(r"\b(?:cnc|lathe|machine)\b", blob) else
            "robot" if re.search(r"\b(?:robot|mech)\b", blob) else
            "watch"
        )
        return "product3d", sub
    return "render", ""


def discover_design_3d_candidates(seen_urls, seen_titles):
    buckets = {k: [] for k in DESIGN_CATEGORIES}
    added = set()

    def push(cat, c):
        ukeys = canonical_url_keys(c.get("url"))
        t = (c.get("title") or "").strip().lower()
        if not ukeys or len(c.get("galleryImgs") or []) < 5:
            return
        if any(k in seen_urls or k in added for k in ukeys) or t in seen_titles:
            return
        for k in ukeys:
            added.add(k)
        buckets[cat].append(c)

    # 1. BlenderArtists Hall of Fame (monthly + quarterly + yearly + all-time featured, likes >= 90, >=1000px HD renders)
    ba_topics_all = {}
    for ep in (
        "https://blenderartists.org/tag/featured.json?order=likes&period=monthly",
        "https://blenderartists.org/tag/featured.json?order=likes&period=quarterly",
        "https://blenderartists.org/tag/featured.json?order=likes&period=yearly",
        "https://blenderartists.org/tag/featured.json?order=likes&period=all",
    ):
        d = fetch_json(ep)
        for topic in d.get("topic_list", {}).get("topics", []):
            tid = topic.get("id")
            if tid and (topic.get("like_count") or 0) >= 90:
                ba_topics_all[tid] = topic

    ba_sorted = sorted(ba_topics_all.values(), key=lambda x: -(x.get("like_count") or 0))
    ba_fetched = 0
    for topic in ba_sorted:
        if ba_fetched >= 16:
            break
        title = (topic.get("title") or "").strip()
        tid = topic.get("id")
        if not is_single_work_title(title):
            continue
        url = f"https://blenderartists.org/t/{topic.get('slug', 'work')}/{tid}"
        if any(k in seen_urls for k in canonical_url_keys(url)) or title.lower() in seen_titles:
            continue
        ba_fetched += 1
        td = fetch_json(f"https://blenderartists.org/t/{tid}.json")
        posts = (td.get("post_stream") or {}).get("posts") or []
        if not posts:
            continue
        p0 = posts[0]
        cooked = p0.get("cooked") or ""
        found = re.findall(
            r'https://blenderartists\.org/uploads/default/(?:original|optimized)/[^"\'\s<>]+?\.(?:jpg|jpeg|png|webp|gif)',
            cooked,
            re.I,
        )
        by_hash = {}
        ordered_hashes = []
        for u in found:
            if BAD_IMG_RE.search(u):
                continue
            m_h = re.search(r"/([0-9a-f]{20,40})", u, re.I)
            hkey = m_h.group(1).lower() if m_h else u.rsplit("/", 1)[-1].lower()
            m_w = re.search(r"_(\d{3,4})x(\d{3,4})\.", u)
            opt_w = int(m_w.group(1)) if m_w else 0
            is_hd_opt = "/optimized/" in u and opt_w >= 1000
            is_orig = "/original/" in u
            if hkey not in by_hash:
                by_hash[hkey] = (u, is_hd_opt, is_orig, opt_w)
                ordered_hashes.append(hkey)
            else:
                _, cur_hd_opt, cur_orig, cur_w = by_hash[hkey]
                if is_hd_opt and (not cur_hd_opt or opt_w > cur_w):
                    by_hash[hkey] = (u, is_hd_opt, is_orig, opt_w)
                elif is_orig and not cur_hd_opt and not cur_orig:
                    by_hash[hkey] = (u, is_hd_opt, is_orig, opt_w)
        gallery = [by_hash[h][0] for h in ordered_hashes]
        if len(gallery) < 5:
            continue
        cat, sub_kind = classify_blender_topic(title, topic.get("tags") or [])
        author = p0.get("name") or p0.get("username") or "Blender Master"
        likes = topic.get("like_count") or 0
        views = topic.get("views") or 0
        desc = clean_plain_text(cooked, 190)
        push(cat, {
            "track": "design",
            "category": cat,
            "subKind": sub_kind,
            "source": "BlenderArtists Hall of Fame",
            "title": title,
            "url": url,
            "galleryImgs": gallery[:14],
            "preferNativeAnim": True,
            "author": author,
            "likes": likes,
            "views": views,
            "score": 220 + min(likes, 1200),
            "description": desc or f"BlenderArtists 殿堂级高赞 3D 作品（{author} · {likes} 赞 · {views} 浏览）。",
            "tags": [CATEGORY_META[cat], "Blender 殿堂", f"{likes} Likes"],
        })
        time.sleep(0.2)

    # 2. ArchDaily RSS -> large_jpg (1600px+ HD architectural photography)
    ad_xml = fetch_text("https://www.archdaily.com/rss")
    if ad_xml:
        try:
            root = ET.fromstring(ad_xml)
            ad_checked = 0
            for item in root.findall(".//item")[:10]:
                if ad_checked >= 3:
                    break
                title = clean_plain_text(item.findtext("title"), 110)
                link = (item.findtext("link") or "").strip()
                if not link or not is_single_work_title(title) or CRAFT_NOISE_RE.search(title):
                    continue
                if any(k in seen_urls for k in canonical_url_keys(link)) or title.lower() in seen_titles:
                    continue
                ad_checked += 1
                page = fetch_text(link, timeout=15)
                if not page:
                    continue
                raw_imgs = re.findall(
                    r"https://images\.adsttc\.com/media/images/([0-9a-f/]+)/(?:large_jpg|medium_jpg)/([^\"'\s?]+?\.(?:jpg|jpeg|webp))",
                    page,
                    re.I,
                )
                photos = []
                seen_id = set()
                for img_id, fname in raw_imgs:
                    if img_id in seen_id or PLAN_HINT_RE.search(fname):
                        continue
                    seen_id.add(img_id)
                    photos.append(f"https://images.adsttc.com/media/images/{img_id}/large_jpg/{fname}")
                if len(photos) < 5:
                    continue
                desc = clean_plain_text(item.findtext("description") or "", 190)
                push("architecture", {
                    "track": "design",
                    "category": "architecture",
                    "source": "ArchDaily HD",
                    "title": title,
                    "url": link,
                    "galleryImgs": photos[:14],
                    "author": "ArchDaily Featured",
                    "score": 195 + min(len(photos), 25),
                    "description": desc or f"ArchDaily 全球建筑超清实景画廊：{title}。",
                    "tags": ["建筑", "ArchDaily", "国际建筑"],
                })
        except Exception as e:
            print(f"[WARN] ArchDaily parse failed: {e}", file=sys.stderr, flush=True)

    # 3. Dezeen Architecture & Design / Colossal Fine Art / Designboom (HD editorial multi-photo galleries)
    editorial_feeds = [
        ("architecture", "Dezeen Architecture", "https://www.dezeen.com/architecture/feed/", 205),
        ("industrial", "Dezeen Design", "https://www.dezeen.com/design/feed/", 210),
        ("industrial", "Designboom Design", "https://www.designboom.com/design/feed/", 195),
        ("art", "Colossal Fine Art", "https://www.thisiscolossal.com/feed/", 205),
        ("art", "Designboom Art", "https://www.designboom.com/art/feed/", 195),
    ]
    for cat, source_name, feed_url, base_score in editorial_feeds:
        raw_xml = fetch_text(feed_url, timeout=15)
        if not raw_xml:
            continue
        try:
            root = ET.fromstring(raw_xml)
            for item in root.findall(".//item")[:12]:
                title = clean_plain_text(item.findtext("title"), 115)
                link = (item.findtext("link") or "").strip()
                desc = clean_plain_text(item.findtext("description") or "", 200)
                if not link or not is_single_work_title(title) or CRAFT_NOISE_RE.search(f"{title} {desc}"):
                    continue
                imgs = extract_rss_hd_images(item)
                if len(imgs) < 5:
                    continue
                push(cat, {
                    "track": "design",
                    "category": cat,
                    "source": source_name,
                    "title": title,
                    "url": link,
                    "galleryImgs": imgs[:14],
                    "author": source_name,
                    "score": base_score + min(len(imgs), 20),
                    "description": desc or f"{source_name} 精选单品超清画廊：{title}。",
                    "tags": [CATEGORY_META[cat], source_name.split()[0], "单品精品"],
                })
        except Exception as e:
            print(f"[WARN] {source_name} parse failed: {e}", file=sys.stderr, flush=True)

    return buckets


def select_balanced_design(buckets, quota):
    """Always prioritize Hall-of-Fame 3D renders & 3D product boards first, paired with rotating industrial/arch/art."""
    day_idx = datetime.datetime.now(TZ_CN).timetuple().tm_yday
    non_3d = ("industrial", "architecture", "art")
    rotated_non_3d = [non_3d[(day_idx + i) % len(non_3d)] for i in range(len(non_3d))]
    ordered_cats = ["render", "product3d", *rotated_non_3d]
    pools = {
        k: sorted(buckets.get(k, []), key=lambda c: -(c.get("score") or 0))
        for k in DESIGN_CATEGORIES
    }
    picked = []
    # Guarantee at least 1 3D render/product3d at the very front whenever available
    for c3d in ("render", "product3d"):
        if pools[c3d]:
            picked.append(pools[c3d].pop(0))
            break
    while len(picked) < max(quota * 4, 10):
        progressed = False
        for cat in ordered_cats:
            if len(picked) >= max(quota * 4, 10):
                break
            if pools[cat]:
                picked.append(pools[cat].pop(0))
                progressed = True
        if not progressed:
            break
    return picked


def cleanup_prefix(prefix):
    for fp in REFS_DIR.glob(f"{prefix}-*"):
        try:
            fp.unlink()
        except OSError:
            pass
    thumbs_dir = REFS_DIR / "thumbs"
    if thumbs_dir.exists():
        for fp in thumbs_dir.glob(f"{prefix}-*"):
            try:
                fp.unlink()
            except OSError:
                pass


META_DNA_KEYS = {"来源渠道", "模型家族", "自动归属", "图集规范", "精选指标", "作者 / 机构"}


def _detect_tech_signals(blob):
    """Detect concrete technical / visual / rendering architecture traits from work text."""
    b = (blob or "").lower()
    traits = []
    checks = [
        (r"ray\s*trac|path\s*trac|bryce|caustic|refraction", "纯代码光线追踪 / 折射反射着色器（零外部 3D 资产）"),
        (r"three\.?js|webgl|glsl|shader|r3f", "Three.js / WebGL 实时 3D 场景与自定义 Shader 管线"),
        (r"geometry\s*nodes|(?<!no\s)\bblender\b(?!\s*(?:なし|無し))|\bcycles\b|\beevee\b", "Blender 程序化节点（Geometry Nodes）/ Cycles PBR 物理渲染"),
        (r"voxel|isometric|low[- ]?poly|minecraft", "等轴测 / 体素（Voxel）模块化场景构建与软阴影布光"),
        (r"configurator|car|porsche|headphone|watch|product\s+launch|gadget", "3D 单品实时选配器：拖拽旋转、材质切换与价格零延迟联动"),
        (r"synth|sound\s*design|audio|piano|music|keyboard|chord|rhythm", "WebAudio 实时声音合成 + 触感按键光影与声画帧级同步"),
        (r"ascii|terminal|cli|tui|retro|crt|pixel", "字符/像素栅格着色渲染，高对比等宽视觉秩序"),
        (r"fps|first[- ]?person|shooter|battle|dungeon|delivery|racing|ski|game|platformer|arcade", "60fps 实时游戏循环、紧凑碰撞物理与即时视听反馈"),
        (r"landing\s+page|editorial|portfolio|dashboard|saas|workspace|kanban|calendar", "清晰网格分栏与渐进式信息披露（L0→L1→L2）"),
        (r"timber|wood|concrete|courtyard|house|villa|pavilion|facade|brick|architect|building", "建筑材质诚实表达、自然采光路径与体量比例秩序"),
        (r"walkman|cnc|lathe|robot|camera|industrial|chair|lamp|bike|hardware|mechanical", "硬表面工业倒角公差、金属拉丝/阳极氧化 PBR 与精密结构分缝"),
        (r"embroid|sculpt|ceramic|painting|installation|kinetic|textile|paper|glass|art", "手作/装置微观肌理、主体负空间留白与博物馆级定向布光"),
    ]
    for pat, desc in checks:
        if re.search(pat, b, re.I):
            traits.append(desc)
    return traits


def _category_redlines(cat, blob=""):
    """Return concrete, actionable engineering/design redlines (DON'T) tailored to the work's discipline."""
    b = (blob or "").lower()
    if cat == "game":
        return [
            "游戏 HUD 面积严格控制在视口 10% 以内，首屏直接进可玩/实机画面，禁止重型弹窗菜单遮挡主场景",
            "操作反馈必须联动镜头微抖/FOV/粒子或音效，确保 60fps 稳定主循环并兼容键盘与移动端触控",
            "禁止堆砌廉价全屏发光模糊掩盖弱玩法，优先打磨核心循环手感、碰撞边界与清晰的视觉引导",
        ]
    if cat == "app":
        return [
            "高频交互（切换/输入/音画触发）响应延迟控制在 16–100ms 内，禁止无意义 loading 遮罩打断操作流",
            "信息面板靠 1px 细线与明度阶梯分层，高纯度强调色全屏最多 1–2 个，严禁花哨渐变抢夺数据焦点",
            "核心功能必须全键盘可达并给出清晰焦点态，数字指标与状态读数统一使用 tabular-nums 等宽对齐",
        ]
    if cat in ("web", "product"):
        if "configurator" in b or "3d" in b:
            return [
                "3D 选配切换材质/配色/细节必须零延迟实时反映在主舞台与价格上，绝不整页刷新或卡顿掉帧",
                "文案与操控面板必须与 3D 主视觉错位排布，禁止文字直接叠压在模型高光焦点区域",
                "对移动端自动降档像素比/粒子数，并提供 prefers-reduced-motion 静态高清退化方案",
            ]
        return [
            "首屏视觉锚点与核心 CTA 在 1 秒内建立清晰层次，严禁堆砌多余装饰徽章、重阴影卡片与廉价紫粉渐变",
            "严格执行 2 套以内字体与模块化字阶（Type Scale），正文行宽控制在舒适阅读区间并保障高对比度",
            "桌面端与移动端分别校验网格断点与触控热区，所有微交互动效必须克制且服务于状态反馈",
        ]
    if cat == "design":
        return [
            "画面必须确立唯一视觉主锚点（Hero Focal Point），用留白、景深与明暗对比建立层次而非元素堆砌",
            "着色器/动画需做好性能兜底（合理分辨率上限与帧率节流），并确保暗场高光不过曝、暗部不死黑",
            "禁止在未确定色板与镜头节奏前盲目堆叠粒子或滤镜，所有动态过渡保持统一缓动曲线",
        ]
    if cat == "architecture":
        return [
            "建筑表现严禁过度广角导致立面竖线严重倾斜，需保持建筑摄影级透视校正与真实尺度参考",
            "自然光影与室内外材质过渡（木/混凝土/石材/玻璃）必须遵循真实物理反射与漫射逻辑，避免塑料感",
            "空间叙事需按「环境关系 → 立面体量 → 细部节点 → 室内光影」层层推进，避免孤立贴图堆砌",
        ]
    if cat in ("product3d", "industrial"):
        return [
            "工业/商品 3D 展板必须使用 70–100mm 等效长焦零畸变机位，严禁广角拍出变形廉价感",
            "硬表面金属/车漆/塑胶禁止平铺环境光导致发灰，需用窄条高对比影棚反光板拉出锋利高光渐变与倒角高光",
            "主体底部必须保留细腻接触阴影（Contact Shadow），接缝、铭牌、按键与内部光学结构需建出真实几何细节",
        ]
    if cat == "render":
        return [
            "3D 渲染必须建立清晰主光/轮廓光/环境补光三层布光，避免全局均匀亮光破坏立体纵深与空气透视",
            "程序化资产（如 Geometry Nodes/散射群组）需加入微尺度随机扰动与表面磨损 Roughness 贴图，消除机械重复感",
            "构图严格遵循三分法或等轴测呼吸留白，确保前景/中景/背景层次分明且聚焦核心主体",
        ]
    # art / spatial
    return [
        "艺术与空间呈现必须保留充分的负空间（Negative Space）让材质肌理与造型剪影成为绝对主角",
        "定向光与微距景深需突出表面工艺质感（纤维/雕塑/陶瓷/光影折射），避免过度锐化与过饱和失真",
        "整组画面保持统一的色温基调与展陈秩序，不为追求热闹叠加破坏氛围的多余界面装饰",
    ]


def _build_tool_workflow_block(title, cat, model_name, blob, color_dna):
    """Generate a concrete, anti-plastic, tool-assisted 4-step workflow embedded directly inside the copyable Agent Prompt."""
    b = (blob or "").lower()
    mdl = model_name or "Claude Fable 5.2 / GPT-6.3 Astra / DeepSeek-V4.1-Flash-1214"
    if re.search(r"blender\s*mcp|\bblender\b|\bcycles\b|geometry\s*nodes|sculpt", b):
        tools = "Blender Python (bpy/bmesh) + Blender MCP / Geometry Nodes + Cycles PBR（导 GLB 至 Three.js WebGL）"
        step2 = "通过 Blender MCP / bpy 脚本程序化建出主体几何与 1–2mm 真实硬表面倒角，拆分独立材质槽并烘焙法线/AO 贴图"
        step3 = "架设三点影棚光 + HDRI 环境反射 + ACES Filmic 色调映射，赋予真实 Roughness 微表面磨损与接触阴影，彻底杜绝塑料感"
    elif re.search(r"ray\s*trac|path\s*trac|shader|glsl|webgpu|caustic|volumetric|fluid|optics", b):
        tools = "WebGL2 / WebGPU + 自定义 GLSL/WGSL Fragment Shader + Three.js Post-Processing (ACES Filmic + Bloom 限幅)"
        step2 = "手写全屏/网格自定义着色器（SDF 几何、物理光照 BRDF、折射/体积雾或流体步进），将关键光学参数暴露为实时调控面板"
        step3 = "启用 sRGB 线性工作流与 ACES Filmic ToneMapping，加入微噪点胶片颗粒与暗部细节保留，严禁过曝死白与廉价荧光塑料色"
    elif cat == "game":
        tools = "Three.js / WebGL (或 HTML5 Canvas 2D/3D) + 固定步长物理引擎 (60fps) + WebAudio 程序化音效合成"
        step2 = "先搭好固定时间步长主循环、输入响应（WASD/鼠标/触控）、碰撞判定与镜头阻尼追踪，首屏 0 遮挡直入可玩实机"
        step3 = "统一物理材质糙度、柔和方向阴影与大气远景雾效（FogExp2），用细腻受击反馈/镜头微抖/粒子取代廉价发光塑料块"
    elif re.search(r"synth|audio|fft|sequencer|piano|music|chord|metronome", b):
        tools = "WebAudio API (AudioWorklet/Oscillator/AnalyserNode) + Canvas/WebGL 60fps 声画同步渲染 + 触感拟物 UI"
        step2 = "构建低延迟音频图（振荡器/滤波器/包络/FFT 频谱），把旋钮、推子与键盘触控直接绑定至 AudioParam 零卡顿响应"
        step3 = "界面采用拉丝金属/哑光硬件面板微质感 + 1px 精密刻度线 + 等宽读数（tabular-nums），杜绝花哨渐变塑料面板"
    elif cat in ("architecture", "industrial", "product3d", "render", "art"):
        tools = "Blender 4.x (bpy/Cycles PBR) + Three.js 展板查看器（可选 HDRI 影棚与 70–100mm 长焦零畸变镜头）"
        step2 = "严格按真实工业/建筑尺度建模，做出分缝线、倒角、内部结构与自然材质过渡，避免低模圆润失真"
        step3 = "使用长焦机位 + 定向柔光/窄条反光板勾勒金属与玻璃高光渐变，保留细腻地面接触阴影与负空间呼吸感"
    else:
        tools = "Three.js / WebGL 实时 3D 舞台 + 现代 HTML/CSS Design Tokens + 硬件加速微交互"
        step2 = "以单一 3D/核心交互主体占领首屏视觉锚点，将操控与信息面板错位排布，确保所有参数切换 0 延迟实时联动"
        step3 = "严格执行 ACES 光影层次、微表面 PBR 材质与 1px 细线明度分层，严禁廉价紫粉渐变、重阴影卡片与塑料感低模"

    summary = f"{mdl} × {tools}"
    block = (
        f"【可直接执行的 AI 工具实战工作流】\n"
        f"- 推荐驱动模型：{mdl}（或最新 Claude 5.6 / GPT-6.3 / DeepSeek 1214+）\n"
        f"- 借助工具与引擎链：{tools}\n"
        f"- 视觉去塑料红线：严格遵循色板（{color_dna}），使用物理 PBR 粗糙度/金属度与 ACES Filmic 色调映射，禁用廉价霓虹纯色、默认平滑塑料球与死灰平光。\n"
        f"- 执行步骤：\n"
        f"  1. [立项与 Token] 先锁定画幅比例、主色板与极简 2 字体体系，建立单文件/模块化脚手架；\n"
        f"  2. [核心构建] {step2}；\n"
        f"  3. [质感去塑料打磨] {step3}；\n"
        f"  4. [实机验收] 启动本地预览检查 60fps 帧率、首屏直出交互、桌面/移动端自适应及控制台零报错。"
    )
    return summary, block


def synthesize_rich_dna_and_prompt(
    *,
    title,
    cat,
    source,
    source_url,
    model_name="",
    model_family="",
    description="",
    refs=None,
    labels=None,
    author="",
    likes=None,
    views=None,
    allow_remote_palette=False,
):
    """
    Build authentic, Agent-ready Design DNA (4 concrete rows including tool workflow), actionable anti-plastic
    redline notes, optional upgraded essence, demoUrl, and executable workflow-embedded originalPrompt for ANY work.
    """
    cat_cn = CATEGORY_META.get(cat, "设计")
    url_l = (source_url or "").lower()
    palette = extract_visual_palette(refs or [], allow_remote_fallback=allow_remote_palette)
    palette_str = palette["summary"] if palette else (
        "暗场高对比 · 建议采用低明度近黑基底搭配 1–2 个高纯度功能强调色"
        if cat in ("game", "render", "design", "product3d")
        else "中性高对比 · 建议以克制中性底色托起主体材质与核心视觉锚点"
    )

    # ---------- Case 1: VibeFather (real DESIGN.md + prompt.md from awesome-vibe-coding-websites) ----------
    if "vibefather.ai/templates/" in url_l or source == "VibeFather":
        slug = ""
        if "/templates/" in url_l:
            slug = url_l.split("?")[0].rstrip("/").rsplit("/templates/", 1)[-1]
        spec = fetch_vibefather_specs(slug)
        colors_list = spec.get("colors") or []
        if colors_list:
            color_dna = " / ".join(f"{k} {hx}" if k else hx for k, hx in colors_list[:6])
        else:
            color_dna = palette_str

        fonts_list = spec.get("fonts") or []
        if fonts_list:
            font_dna = " · ".join(fonts_list[:3])
        else:
            font_dna = (
                "几何展示无衬线（700/800）+ 正文 Inter + 数值/代码 JetBrains Mono（tabular-nums）"
                if cat in ("game", "app", "product")
                else "高对比展示字体（Display 600–800）+ 易读无衬线正文 + 等宽技术标签"
            )

        wf_blob = f"{title} {description} {spec.get('brief', '')} {' '.join(labels or [])}"
        traits = _detect_tech_signals(wf_blob)
        layout_dna = (
            spec.get("brief")
            or spec.get("layout")
            or (traits[0] if traits else f"围绕「{title}」构建单页式高完成度 {cat_cn} 体验，首屏即呈现核心视觉与可操作主体")
        )[:175]
        wf_summary, wf_block = _build_tool_workflow_block(title, cat, model_name, wf_blob, color_dna)

        dna = [
            ["工具与复刻工作流", wf_summary],
            ["核心色板", color_dna],
            ["字体体系", font_dna],
            ["核心结构与交互", layout_dna],
        ]
        notes = list(spec.get("redlines") or [])
        for fallback_n in _category_redlines(cat, f"{title} {description}"):
            if len(notes) >= 3:
                break
            if fallback_n not in notes:
                notes.append(fallback_n)

        base_prompt = spec.get("originalPrompt") or (
            f"请参考「{title}」构建一个高完成度、拒绝塑料感的 {cat_cn} 作品。\n\n"
            f"【核心目标】{description or title}\n"
            f"【视觉色板】{color_dna}\n"
            f"【字体体系】{font_dna}\n"
            f"【结构与交互】{layout_dna}"
        )
        orig_prompt = f"{wf_block}\n\n【原版设计规范与提示词】\n{base_prompt}"
        upgraded_essence = (
            spec.get("brief")[:180]
            if spec.get("brief") and (not description or "VibeFather 精选" in description or len(description) < 40)
            else description
        )
        return {
            "dna": dna,
            "notes": notes[:3],
            "notesLabel": "复刻红线 DON'T",
            "originalPrompt": orig_prompt,
            "essence": upgraded_essence,
            "demoUrl": "",
        }

    # ---------- Case 2: Any skillry.dev multi-model AI showcase (GPT-6.3 Astra, Fable 5.2, Gemini 4 Argon, Kimi K3.1, future models!) ----------
    m_sk_url = re.search(r"skillry\.dev/ai-videos/([^/]+)/([^/?#]+)", url_l)
    if m_sk_url or source == "Fable5.2-Showcase" or source.startswith("Skillry-"):
        slug = m_sk_url.group(2).strip("/").lower() if m_sk_url else ""
        rec = fetch_skillry_all_catalogs().get(slug, {})
        title_zh = rec.get("titleZh") or ""
        post_text = re.sub(r"\s+", " ", rec.get("postText") or "").strip()
        verbatim_prompt = (rec.get("promptText") or "").strip()
        handle = f"@{rec['authorHandle']}" if rec.get("authorHandle") else (author or "")
        demo_url = rec.get("demoUrl") or ""
        rec_model = rec.get("modelName") or model_name or "Claude Fable 5.2"
        rec_tags = rec.get("techTags") or []
        w, h = rec.get("width", 0), rec.get("height", 0)
        dur = rec.get("durationSeconds", 0)

        blob = f"{title} {title_zh} {post_text} {verbatim_prompt} {' '.join(rec_tags)} {description}"
        traits = _detect_tech_signals(blob)
        tech_dna = "；".join(traits[:2]) if traits else (
            ("技术栈：" + " / ".join(rec_tags[:4]) + "；") if rec_tags else ""
        ) + "纯代码驱动生成（WebGL / Canvas / Shader / 实时物理），拒绝塑料低模与静态拼图"

        if verbatim_prompt:
            prompt_core = re.sub(r"\s+", " ", verbatim_prompt)[:175]
            dna_prompt_row = ["原版 Prompt 精要", prompt_core]
        elif post_text:
            dna_prompt_row = ["原创作思路（作者实录）", f"{handle + '：' if handle else ''}{post_text[:160]}"]
        else:
            dna_prompt_row = ["核心构想与目标", f"{title_zh or title}（由 {rec_model} 端到端代码生成）"]

        wf_summary, wf_block = _build_tool_workflow_block(title, cat, rec_model, blob, palette_str)

        dna = [
            ["工具与复刻工作流", wf_summary],
            ["实测视觉色板", palette_str],
            dna_prompt_row,
            ["渲染与交互架构", tech_dna],
        ]
        notes = _category_redlines(cat, blob)

        prompt_blocks = [wf_block]
        if verbatim_prompt:
            prompt_blocks.append(f"【原版实测 Prompt（{rec_model}{(' · ' + handle) if handle else ''}）】\n{verbatim_prompt}")
        prompt_blocks.append(
            f"【复刻实现细则 · {title_zh or title}】\n"
            + (f"- 原作者技术说明（{handle}）：{post_text[:260]}\n" if post_text else "")
            + f"- 实测色板规范：{palette_str}\n"
            + f"- 推荐技术架构：{tech_dna}\n"
            + (f"- 可对照原版实机 Demo：{demo_url}\n" if demo_url else "")
            + "- 首屏直接呈现可交互实机画面，严禁塑料低模与廉价渐变。"
        )

        upgraded_essence = description
        if title_zh or post_text or verbatim_prompt:
            parts = []
            if title_zh:
                parts.append(f"{title_zh}。")
            if post_text:
                parts.append(f"作者 {handle} 实录：{post_text[:150]}")
            elif verbatim_prompt and (not description or len(description) < 35):
                parts.append(f"{rec_model} 实机复刻：{re.sub(r'\\s+', ' ', verbatim_prompt)[:150]}")
            elif not description or "前沿高赞实机作品" in description:
                parts.append(f"{rec_model} 端到端代码生成的高完成度{cat_cn}实机作品。")
            upgraded_essence = " ".join(parts).strip()

        return {
            "dna": dna,
            "notes": notes[:3],
            "notesLabel": "可迁移要点 & 避坑",
            "originalPrompt": "\n\n".join(prompt_blocks),
            "essence": upgraded_essence,
            "demoUrl": demo_url,
        }

    # ---------- Case 3: Track B World Design / 3D / Blender / ArchDaily / Dezeen / Sketchfab ----------
    blob = f"{title} {description} {' '.join(labels or [])}"
    traits = _detect_tech_signals(blob)
    is_3d_or_design = cat in ("architecture", "industrial", "art", "render", "spatial", "product3d")
    wf_summary, wf_block = _build_tool_workflow_block(title, cat, model_name or "Blender MCP / Claude Fable 5.2", blob, palette_str)

    if cat == "architecture":
        struct_row = ["建筑体量与空间秩序", (traits[0] if traits else "通过清晰立面比例、室内外灰空间过渡与自然采光动线建立建筑雕塑感") + f"（参考：{title[:48]}）"]
        mat_row = ["材质与自然采光", "诚实呈现建筑原材肌理（木材/混凝土/砖石/低反射玻璃），以斜射日光勾勒体量阴影层次"]
        cam_row = ["摄影构图与机位", "建筑人视平拍与竖线透视校正，按「远景环境 → 立面主视觉 → 细部节点 → 室内光影」叙事"]
        notes_label = "设计精髓 & 避坑"
    elif cat in ("product3d", "industrial"):
        struct_row = ["工业造型与硬表面结构", traits[0] if traits else "遵循真实工业 CAD 比例、精密分缝线与 1–2mm 锐利结构倒角，杜绝圆润低模感"]
        mat_row = ["PBR 材质与影棚布光", "区分金属拉丝/阳极氧化/Clearcoat 车漆/哑光塑胶独立 Roughness 通道，配窄条硬光勾勒轮廓高光"]
        cam_row = ["展板四机位规范", "70–100mm 等效长焦零畸变：前 3/4 英雄角 → 微距细节特写 → 侧视/正视剪影 → 接触阴影收底"]
        notes_label = "3D 展板规范" if cat == "product3d" else "设计精髓 & 避坑"
    elif cat == "render":
        metric_note = f"（{likes} Likes 殿堂高赞）" if likes else ""
        struct_row = ["3D 场景与建模结构", (traits[0] if traits else "高密度硬表面/程序化建模资产组合，前景中景远景建立明确尺度纵深") + metric_note]
        mat_row = ["渲染材质与布光层次", "主光 + 边缘轮廓光 + 柔和环境补光三层布光，表面叠加微尺度纹理与物理高光衰减"]
        cam_row = ["镜头焦点与氛围", "浅景深与空气透视聚焦视觉核心，确保暗部保留细节、高光不过曝"]
        notes_label = "设计精髓 & 避坑"
    elif cat in ("art", "spatial"):
        struct_row = ["艺术构成与空间张力", traits[0] if traits else "极简负空间容器承托核心雕塑/装置/手作形态，强调轮廓剪影与韵律秩序"]
        mat_row = ["表面肌理与光影氛围", "博物馆级定向柔光突出微观质感、半透明折射或材质温度，保持克制色温统一"]
        cam_row = ["展陈视角编排", "主视觉全景 → 材质微距特写 → 多角度尺度关系，完整传达情绪与工艺精度"]
        notes_label = "设计精髓 & 避坑"
    else:
        struct_row = ["核心架构与交互", traits[0] if traits else f"面向「{title}」构建高效、清晰、键盘友好的工程化交互界面"]
        mat_row = ["字体与信息密度", "等宽数据字体（tabular-nums）+ 1px 细线分层 + 明度阶梯替代重阴影卡片"]
        cam_row = ["体验闭环与性能", "零多余装饰、操作即时反馈 ≤ 100ms，兼顾桌面高密度与移动端可读性"]
        notes_label = "复刻红线 DON'T"

    dna = [
        ["工具与复刻工作流", wf_summary],
        ["实测视觉色板", palette_str],
        struct_row,
        mat_row,
    ]
    notes = _category_redlines(cat, blob)

    if is_3d_or_design:
        orig_prompt = (
            f"{wf_block}\n\n"
            f"【视觉与工艺标杆 · {title}】\n"
            f"- 核心参考：{description or title}\n"
            f"- {struct_row[0]}：{struct_row[1]}\n"
            f"- {mat_row[0]}：{mat_row[1]}\n"
            f"- {cam_row[0]}：{cam_row[1]}\n"
            f"- 参考原站：{source_url}"
        )
    else:
        orig_prompt = (
            f"{wf_block}\n\n"
            f"【实现参考 · {title}】\n"
            f"- 核心定位：{description or title}\n"
            f"- {struct_row[0]}：{struct_row[1]}\n"
            f"- {mat_row[0]}：{mat_row[1]}\n"
            f"- {cam_row[0]}：{cam_row[1]}"
        )

    return {
        "dna": dna,
        "notes": notes[:3],
        "notesLabel": notes_label,
        "originalPrompt": orig_prompt,
        "essence": description,
        "demoUrl": "",
    }


def build_item(cand, key, item_id, date_str, now_ms, idx, refs):
    cat = cand["category"]
    cat_cn = CATEGORY_META.get(cat, "设计")
    source = cand.get("source", "Upstream")

    if cand.get("track") == "design":
        routed_views = ["daily", "product3d"] if cat == "product3d" else ["daily", "awards"]
        author = cand.get("author") or source
        likes = cand.get("likes")
        enriched = synthesize_rich_dna_and_prompt(
            title=cand["title"],
            cat=cat,
            source=source,
            source_url=cand["url"],
            description=cand.get("description") or f"来自 {source} 的每日高质单品{cat_cn}作品。",
            refs=refs,
            labels=cand.get("tags") or [],
            author=author,
            likes=likes,
            views=cand.get("views"),
        )
        item = {
            "id": item_id,
            "key": key,
            "type": "daily",
            "category": cat,
            "routedViews": routed_views,
            "discoveredDate": date_str,
            "title": cand["title"],
            "domain": f"每日精选 / {cat_cn} · {source}",
            "status": "backlog",
            "priority": 1,
            "starred": False,
            "labels": list(dict.fromkeys([cat_cn, *(cand.get("tags") or [])]))[:4],
            "essence": enriched["essence"] or cand.get("description") or f"来自 {source} 的每日高质单品{cat_cn}作品。",
            "dna": enriched["dna"],
            "notes": enriched["notes"],
            "notesLabel": enriched["notesLabel"],
            "originalPrompt": enriched["originalPrompt"],
            "sourceUrl": cand["url"],
            "updatedAt": now_ms - idx * 1000,
            "refs": refs,
        }
        if cand.get("subKind"):
            item["subKind"] = cand["subKind"]
        return item

    # Track A: Real AI Work (Claude-leaning + Other Top Models, Game-heavy + Web/App)
    mf = cand.get("modelFamily", "other")
    mn = cand.get("modelName", "Multi-Model AI")
    routed_views = compute_ai_routed_views(cat, mf)
    enriched = synthesize_rich_dna_and_prompt(
        title=cand["title"],
        cat=cat,
        source=source,
        source_url=cand["url"],
        model_name=mn,
        model_family=mf,
        description=cand.get("description") or f"来自 {source} 的前沿 AI {cat_cn}作品，由 {mn} 驱动构建。",
        refs=refs,
        labels=[cat_cn, mn, source],
    )
    item = {
        "id": item_id,
        "key": key,
        "type": "daily",
        "category": cat,
        "modelFamily": mf,
        "modelName": mn,
        "routedViews": routed_views,
        "discoveredDate": date_str,
        "title": cand["title"],
        "domain": f"每日精选 / {cat_cn} · {source}",
        "status": "backlog",
        "priority": 1 if cat == "game" else 2,
        "starred": False,
        "labels": list(dict.fromkeys([cat_cn, mn, source]))[:4],
        "essence": enriched["essence"] or cand.get("description") or f"来自 {source} 的前沿 AI {cat_cn}作品，由 {mn} 驱动构建。",
        "dna": enriched["dna"],
        "notes": enriched["notes"],
        "notesLabel": enriched["notesLabel"],
        "originalPrompt": enriched["originalPrompt"],
        "sourceUrl": cand["url"],
        "updatedAt": now_ms - idx * 1000,
        "refs": refs,
    }
    if enriched.get("demoUrl"):
        item["demoUrl"] = enriched["demoUrl"]
    if cand.get("canonicalId"):
        item["canonicalId"] = cand["canonicalId"]
    return item


def enrich_existing_feed(allow_remote_palette=True):
    """Backfill real Design DNA, redlines, and executable Agent Prompts for any meta-only or promptless items in daily-feed.json."""
    feed = load_feed()
    items = feed.get("items", [])
    upgraded = 0
    prompt_only = 0

    for it in items:
        dna = it.get("dna") or []
        is_meta_dna = (not dna) or any(row and row[0] in META_DNA_KEYS for row in dna)
        has_prompt = bool((it.get("originalPrompt") or "").strip())
        if not is_meta_dna and has_prompt:
            continue

        url = it.get("sourceUrl") or ""
        domain = it.get("domain") or ""
        source = ""
        if "skillry.dev/ai-videos/fable5-2/" in url.lower():
            source = "Fable5.2-Showcase"
        elif "vibefather.ai/templates/" in url.lower():
            source = "VibeFather"
        elif "·" in domain:
            source = domain.split("·")[-1].strip()
        elif dna and dna[0][0] == "来源渠道":
            source = dna[0][1]

        likes = None
        for lb in (it.get("labels") or []):
            m_lk = re.search(r"(\d+)\s*Likes", str(lb), re.I)
            if m_lk:
                likes = int(m_lk.group(1))
                break

        enriched = synthesize_rich_dna_and_prompt(
            title=it.get("title", ""),
            cat=it.get("category", "design"),
            source=source,
            source_url=url,
            model_name=it.get("modelName", ""),
            model_family=it.get("modelFamily", ""),
            description=it.get("essence", ""),
            refs=it.get("refs") or [],
            labels=it.get("labels") or [],
            likes=likes,
            allow_remote_palette=allow_remote_palette,
        )

        if is_meta_dna:
            it["dna"] = enriched["dna"]
            it["notes"] = enriched["notes"]
            it["notesLabel"] = enriched["notesLabel"]
            if enriched.get("essence"):
                it["essence"] = enriched["essence"]
            it["originalPrompt"] = enriched["originalPrompt"]
            if enriched.get("demoUrl"):
                it["demoUrl"] = enriched["demoUrl"]
            upgraded += 1
            print(f"  [ENRICH] {it.get('key'):6s} | {source:20s} | dna0={it['dna'][0][0]} | prompt_len={len(it['originalPrompt'])}", flush=True)
        elif not has_prompt:
            # Preserve handcrafted DY-1..DY-5 dna/notes untouched, only attach real originalPrompt!
            it["originalPrompt"] = enriched["originalPrompt"]
            prompt_only += 1
            print(f"  [PROMPT] {it.get('key'):6s} | kept handcrafted DNA | attached prompt_len={len(it['originalPrompt'])}", flush=True)

    if upgraded or prompt_only:
        save_feed(feed)
    print(f"[ENRICH DONE] upgraded_dna={upgraded}, added_prompt_only={prompt_only}, total_items={len(items)}", flush=True)
    return upgraded, prompt_only


def prune_old_daily_items(feed, max_items):
    items = feed.get("items", [])
    if max_items <= 0 or len(items) <= max_items:
        return
    kept = items[:max_items]
    dropped = items[max_items:]
    feed["items"] = kept
    still_used = {r["src"].lstrip("./") for it in kept for r in it.get("refs", []) if r.get("src")}
    removed = 0
    for it in dropped:
        for r in it.get("refs", []):
            src = (r.get("src") or "").lstrip("./")
            if src.startswith("assets/refs/daily-") and src not in still_used:
                fp = ROOT / src
                if fp.exists():
                    fp.unlink()
                    removed += 1
                thumb_fp = REFS_DIR / "thumbs" / f"{Path(src).stem}.webp"
                if thumb_fp.exists():
                    thumb_fp.unlink()
    if removed:
        print(f"[PRUNE] Trimmed {len(dropped)} old items and removed {removed} orphaned daily refs.")


def verify_six_pack(refs):
    """Hard invariant check: exactly 6 files on disk = 1 multi-frame animated .webp + 5 .jpgs + 6 fast thumbs."""
    if len(refs) != 6:
        return False
    first = refs[0].get("src", "")
    if not first.endswith(".webp"):
        return False
    p0 = ROOT / first.lstrip("./")
    if not p0.exists():
        return False
    try:
        with Image.open(p0) as im:
            if getattr(im, "n_frames", 1) < 5:
                return False
    except Exception:
        return False
    if not (REFS_DIR / "thumbs" / f"{p0.stem}.webp").exists():
        return False
    for r in refs[1:]:
        s = r.get("src", "")
        p = ROOT / s.lstrip("./")
        if not s.endswith(".jpg") or not p.exists():
            return False
        if not (REFS_DIR / "thumbs" / f"{p.stem}.webp").exists():
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Daily 15-item updater for 东东设计万物 (13 AI dynamic multi-model + 2 Design/3D, anti-reskin, 1 anim + 5 work photos)")
    parser.add_argument("--ai-quota", type=int, default=int(os.environ.get("AI_QUOTA", "13")), help="Cutting-edge AI works per run (default: 13)")
    parser.add_argument("--design-quota", type=int, default=int(os.environ.get("DESIGN_QUOTA", "2")), help="High-quality World Design / 3D works per run (default: 2)")
    parser.add_argument("--max-items", type=int, default=int(os.environ.get("MAX_FEED_ITEMS", "600")), help="Rolling daily archive cap (default: 600)")
    parser.add_argument("--skip-if-today", action="store_true", help="Exit cleanly if items for today (Asia/Shanghai) were already ingested")
    parser.add_argument("--replace-today", action="store_true", help="Replace today's (Asia/Shanghai) existing batch cleanly with a fresh 15-work batch")
    parser.add_argument("--enrich-all", action="store_true", help="Backfill real Design DNA & executable Agent Prompts for existing daily-feed.json items")
    parser.add_argument("--feed-file", type=Path, default=None, help="Optional override feed JSON path (useful for --dry-run testing)")
    parser.add_argument("--dry-run", action="store_true", help="Discover and print selected 15 works without modifying files")
    args = parser.parse_args()

    global FEED_PATH
    if args.feed_file is not None:
        FEED_PATH = args.feed_file

    if args.enrich_all:
        enrich_existing_feed(allow_remote_palette=True)
        return

    existing_feed = load_feed()
    today_str = today_dash()
    if args.skip_if_today and not args.replace_today and not args.dry_run:
        today_count = sum(1 for it in existing_feed.get("items", []) if it.get("discoveredDate") == today_str)
        if today_count > 0:
            print(f"[SKIP] Today ({today_str}) already has {today_count} ingested works; skipping duplicate scheduled run.", flush=True)
            return

    ai_quota = max(0, min(args.ai_quota, 25))
    design_quota = max(0, min(args.design_quota, 10))
    total_target = ai_quota + design_quota

    exclude_date = today_str if args.replace_today else None
    history_items = [
        it for it in existing_feed.get("items", [])
        if not (exclude_date and it.get("discoveredDate") == exclude_date)
    ]
    old_today_items = [
        it for it in existing_feed.get("items", [])
        if exclude_date and it.get("discoveredDate") == exclude_date
    ]
    if args.replace_today:
        print(
            f"[REPLACE-TODAY] Will cleanly replace {len(old_today_items)} existing works from {today_str} "
            f"(keeping {len(history_items)} historical works untouched).",
            flush=True,
        )

    seen_urls, seen_titles = existing_urls_and_titles(exclude_date=exclude_date)
    recent_7d_arch, recent_150_tokens = build_recent_diversity_state(history_items)
    _, live_model_ranks = fetch_vibefather_live_models() if ai_quota > 0 else ([], {})

    print(
        f"[1/3] Discovering Track A (Dynamic Multi-Model AI target={ai_quota}) & Track B (Design/3D target={design_quota}) "
        f"[anti-reskin: {len(recent_7d_arch)} recent archetypes, {len(recent_150_tokens)} history fingerprints]...",
        flush=True,
    )
    ai_raw = discover_ai_candidates(seen_urls, seen_titles, live_model_ranks=live_model_ranks) if ai_quota > 0 else []
    design_buckets = discover_design_3d_candidates(seen_urls, seen_titles) if design_quota > 0 else {}
    print(f"  Track A AI pool: {len(ai_raw)} unseen candidates", flush=True)
    print(f"  Track B Design/3D pool: { {k: len(v) for k, v in design_buckets.items()} }", flush=True)

    ai_ranked = select_balanced_ai(
        ai_raw,
        ai_quota,
        recent_7d_arch=recent_7d_arch,
        recent_150_tokens=recent_150_tokens,
    ) if ai_quota > 0 else []
    design_ranked = select_balanced_design(design_buckets, design_quota) if design_quota > 0 else []

    if args.dry_run:
        print(f"[2/3] Dry-run preview (target={total_target}: {ai_quota} AI + {design_quota} Design/3D, 6 imgs each):")
        for i, c in enumerate(design_ranked[:design_quota * 2], 1):
            arch = classify_archetype(c.get("title", ""), c.get("description", ""), c.get("tags") or [], c.get("category", ""))
            print(f"  D{i:02d}. [{c['category']:12s}] arch={arch:18s} ({c['source']}) {c['title'][:64]}")
        for i, c in enumerate(ai_ranked[:ai_quota], 1):
            print(
                f"  A{i:02d}. [{c['category']:7s}/{c['modelFamily']:6s}] model={c['modelName']:20s} "
                f"arch={c.get('archetype',''):16s} score={c.get('rankScore',0):5.1f} | {c['title'][:58]}"
            )
        return

    feed = load_feed()
    base_items = [
        it for it in feed.get("items", [])
        if not (args.replace_today and it.get("discoveredDate") == today_str)
    ]
    old_today_srcs = {
        (r.get("src") or "").lstrip("./")
        for it in feed.get("items", [])
        if args.replace_today and it.get("discoveredDate") == today_str
        for r in it.get("refs", [])
        if (r.get("src") or "").lstrip("./").startswith("assets/refs/daily-")
    }
    existing_nums = [
        int(m.group(1))
        for it in base_items
        for m in [re.match(r"DY-(\d+)", it.get("key", ""))]
        if m
    ]
    next_num = max(existing_nums, default=0) + 1
    date_tag = today_compact()
    date_str = today_str
    now_ms = int(time.time() * 1000)
    rev_suffix = f"-r{datetime.datetime.now(TZ_CN).strftime('%H%M')}" if args.replace_today else ""

    today_archs = set()
    today_title_tokens = []
    today_concept_tokens = []

    def ingest_track(pool, quota, label, enforce_distinct_cats=False):
        added = []
        used_cats = set()
        web_ingested = 0
        is_ai = (label == "AI")
        claude_cap = max(6, quota - 7) if is_ai and quota >= 10 else (quota // 2)
        ds_cap = 2 if is_ai and quota >= 8 else (1 if is_ai else 0)
        other_cap = max(1, quota - claude_cap - ds_cap) if is_ai else quota
        track_caps = {"claude": claude_cap, "deepseek": ds_cap, "other": other_cap}
        grp_ingested = {"claude": 0, "deepseek": 0, "other": 0}
        # Track failed URLs/titles in-memory so pass 2/3 never retry a broken video download
        failed_keys = set()

        for pass_num in (1, 2, 3):
            for cand in pool:
                if len(added) >= quota:
                    break
                if enforce_distinct_cats and pass_num == 1 and cand["category"] in used_cats:
                    continue
                if cand.get("track") == "ai" and cand.get("category") == "web":
                    if web_ingested >= 1 or not is_elite_web_candidate(cand):
                        continue
                c_grp = cand.get("slotGroup") or model_slot_group(cand.get("modelName", ""), cand.get("modelFamily", ""))
                if is_ai:
                    if pass_num in (1, 2):
                        if grp_ingested.get(c_grp, 0) >= track_caps.get(c_grp, quota):
                            continue
                        # In pass 1, keep DeepSeek strictly visual (3D/game); allow fallback only in pass 2 if needed
                        if c_grp == "deepseek" and pass_num == 1 and not cand.get("has3dCraft") and cand.get("category") != "game":
                            continue
                    else:
                        # Pass 3 emergency fill to guarantee exact 13/13: still cap DeepSeek at 2 unless zero alternatives
                        if c_grp == "deepseek" and grp_ingested.get("deepseek", 0) >= ds_cap:
                            continue
                ukeys = canonical_url_keys(cand.get("url"))
                if cand.get("canonicalId"):
                    ukeys.append(cand["canonicalId"].lower())
                t = (cand.get("title") or "").strip().lower()
                if not ukeys or any(k in seen_urls or k in failed_keys for k in ukeys) or t in seen_titles:
                    continue
                cand_arch = cand.get("archetype") or classify_archetype(
                    cand.get("title", ""), cand.get("description", ""), cand.get("typeTags") or cand.get("tags") or [], cand.get("category", "")
                )
                cand_t_toks = cand.get("titleTokens") or title_tokens(cand.get("title", ""))
                cand_c_toks = cand.get("conceptTokens") or concept_tokens(cand.get("title", ""), cand.get("description", ""))
                dup_reason = is_reskin_duplicate(
                    cand_arch,
                    cand_t_toks,
                    cand_c_toks,
                    recent_7d_arch,
                    recent_150_tokens,
                    today_archs,
                    today_title_tokens,
                    today_concept_tokens,
                    strict=(pass_num == 1),
                )
                if dup_reason and pass_num < 3:
                    print(f"  [ANTI-RESKIN/{label}] Skip '{cand.get('title', '')[:45]}': {dup_reason}", flush=True)
                    continue
                cur_num = next_num + len(added)
                key = f"DY-{cur_num}"
                item_id = f"dy-{date_tag}-{cur_num}"
                prefix = f"daily-{date_tag}-{cur_num}{rev_suffix}"
                try:
                    if cand.get("track") == "design":
                        refs = save_design_6_refs(prefix, cand)
                        detail = "HD gallery"
                    else:
                        refs, nat_sz, rich = save_ai_6_refs(prefix, cand)
                        detail = f"{nat_sz[0]}x{nat_sz[1]} rich={rich:.0f}"
                except Exception as e:
                    print(f"  [SKIP/{label}] {cand.get('title')}: {e}", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    for k in ukeys:
                        failed_keys.add(k)
                    continue
                if not verify_six_pack(refs):
                    print(f"  [SKIP/{label}] {cand.get('title')}: failed strict 6-image gate", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    for k in ukeys:
                        failed_keys.add(k)
                    continue
                item = build_item(cand, key, item_id, date_str, now_ms, len(added) + 1, refs)
                item["archetype"] = cand_arch
                added.append(item)
                if is_ai:
                    grp_ingested[c_grp] = grp_ingested.get(c_grp, 0) + 1
                for k in ukeys:
                    seen_urls.add(k)
                seen_titles.add(t)
                used_cats.add(cand["category"])
                if cand["category"] == "web":
                    web_ingested += 1
                if not cand_arch.startswith("unique:"):
                    today_archs.add(cand_arch)
                    recent_7d_arch[cand_arch] = recent_7d_arch.get(cand_arch, 0) + 1
                today_title_tokens.append(cand_t_toks)
                today_concept_tokens.append(cand_c_toks)
                print(
                    f"  [OK/{label}] {key} [{item['category']}/{item.get('modelName', 'design')}] "
                    f"arch={cand_arch} {item['title']} ({detail}, 1 anim + 5 refs)",
                    flush=True,
                )
            if len(added) >= quota:
                break
        return added

    print(f"[2/3] Ingesting Track B ({design_quota} high-quality Design/3D works, 1 anim + 5 work photos each)...", flush=True)
    design_ingested = ingest_track(design_ranked, design_quota, "DESIGN", enforce_distinct_cats=True)
    next_num += len(design_ingested)

    print(f"[3/3] Ingesting Track A ({ai_quota} cutting-edge AI works, dynamic multi-model + anti-reskin)...", flush=True)
    ai_ingested = ingest_track(ai_ranked, ai_quota, "AI", enforce_distinct_cats=False)

    ingested = design_ingested + ai_ingested
    if not ingested:
        print("[WARN] Zero new items could be ingested this run; daily-feed.json left unchanged.")
        return

    if args.replace_today and old_today_srcs:
        new_today_srcs = {
            (r.get("src") or "").lstrip("./")
            for it in ingested
            for r in it.get("refs", [])
            if r.get("src")
        }
        removed_old = 0
        for src in old_today_srcs - new_today_srcs:
            fp = ROOT / src
            if fp.exists():
                fp.unlink()
                removed_old += 1
            thumb_fp = REFS_DIR / "thumbs" / f"{Path(src).stem}.webp"
            if thumb_fp.exists():
                thumb_fp.unlink()
        if removed_old:
            print(f"[REPLACE-TODAY] Cleaned up {removed_old} superseded asset files from {today_str}.", flush=True)

    feed["schemaVersion"] = 3
    feed["schedule"] = "GitHub Actions Daily 00:17 CST (+ 03:37 / 06:23 / 10:41 backup)"
    feed["dailyQuota"] = total_target
    feed["aiQuota"] = ai_quota
    feed["designQuota"] = design_quota
    feed["imagesPerWork"] = 6
    feed["maxImagesPerWork"] = 6
    feed["items"] = ingested + base_items
    prune_old_daily_items(feed, args.max_items)
    feed["lastUpdatedAt"] = now_iso()
    total_imgs = sum(len(i["refs"]) for i in ingested)
    game_cnt = sum(1 for i in ai_ingested if i.get("category") == "game")
    claude_cnt = sum(1 for i in ai_ingested if i.get("modelFamily") == "claude")
    model_names = list(dict.fromkeys(i.get("modelName") for i in ai_ingested if i.get("modelName")))[:4]
    feed["lastRunSummary"] = (
        f"{date_str} 自动新增 {len(ingested)} 部（顶尖 AI {len(ai_ingested)} 部：含游戏 {game_cnt} 部 / Claude {claude_cnt} 部"
        f" · {' / '.join(model_names)}，设计/3D 精品 {len(design_ingested)} 部），每部 1 动图 + 5 作品图（共 {total_imgs} 张）"
    )
    save_feed(feed)
    append_seen_history(ingested)
    print(f"DONE: Added {len(ingested)} works ({len(ai_ingested)} AI [games={game_cnt}, claude={claude_cnt}] + {len(design_ingested)} Design/3D, {total_imgs} imgs). Total daily items: {len(feed['items'])}.")


if __name__ == "__main__":
    main()
