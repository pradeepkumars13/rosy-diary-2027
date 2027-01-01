"""AI Photo Memory Analyzer for ROSY DIARY.

Analyzes an uploaded photograph to automatically detect what kind of memory
it represents, assign the right category/album (or route certificates/awards
to Achievements), and suggest a warm title, Polaroid caption, tags, and note.

Supports two engines seamlessly:
1. Gemini Vision API (when ``GEMINI_API_KEY`` is configured in ``.env``)
2. Local Smart Analyzer using Pillow color/edge/filename heuristics (always
   works offline with zero external API keys required)
"""

from __future__ import annotations

import base64
import colorsys
import io
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from flask import current_app

CATEGORY_META: dict[str, dict[str, str]] = {
    "Travel & Outdoors": {
        "color": "#BFD7E8",
        "description": "Landscapes, trips, skies, beaches, mountains, and outdoor adventures.",
        "module": "photo",
    },
    "Nature & Blooms": {
        "color": "#CFE0C3",
        "description": "Flowers, gardens, plants, parks, and peaceful nature scenes.",
        "module": "photo",
    },
    "Celebrations": {
        "color": "#F2C6D4",
        "description": "Birthdays, parties, festivals, cakes, and joyful gatherings.",
        "module": "photo",
    },
    "Food & Cafe": {
        "color": "#EED3B5",
        "description": "Delicious meals, coffee moments, desserts, and cozy cafe dates.",
        "module": "photo",
    },
    "Friends & Moments": {
        "color": "#E6C5CB",
        "description": "Portraits, selfies, smiles, and cherished people moments.",
        "module": "photo",
    },
    "Achievements": {
        "color": "#E8D5A8",
        "description": "Certificates, diplomas, awards, medals, and proud milestones.",
        "module": "achievement",
    },
    "Cozy Everyday": {
        "color": "#D7C9BE",
        "description": "Home scenes, books, study desks, pets, and calm everyday memories.",
        "module": "photo",
    },
}

VALID_CATEGORIES = tuple(CATEGORY_META.keys())

_FILENAME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Achievements": ("cert", "certificate", "diploma", "degree", "award", "trophy", "medal", "badge", "win", "graduation", "honor", "rank"),
    "Celebrations": ("birthday", "bday", "party", "cake", "wedding", "festival", "diwali", "christmas", "xmas", "newyear", "celebrat", "anniversary", "candle", "confetti"),
    "Food & Cafe": ("food", "coffee", "cafe", "latte", "tea", "cake", "pizza", "dinner", "lunch", "breakfast", "brunch", "dessert", "meal", "ramen", "pasta", "snack"),
    "Travel & Outdoors": ("trip", "travel", "beach", "ocean", "sea", "mountain", "hike", "hill", "city", "street", "flight", "airport", "vacation", "holiday", "sunset", "sunrise", "bridge", "temple"),
    "Nature & Blooms": ("flower", "rose", "bloom", "blossom", "garden", "leaf", "tree", "park", "plant", "nature", "forest", "petals"),
    "Friends & Moments": ("friend", "family", "selfie", "portrait", "smile", "group", "squad", "sister", "brother", "mom", "dad", "bestie"),
}


@dataclass
class PhotoAnalysis:
    """Structured result returned by the AI photo memory analyzer."""

    category: str = "Cozy Everyday"
    target_module: str = "photo"  # "photo" | "achievement"
    title: str = "A Special 2027 Moment"
    caption: str = "Saved to remember forever"
    description: str = ""
    tags: list[str] = field(default_factory=list)
    confidence: float = 0.65
    reason: str = ""
    source: str = "local"  # "gemini" | "local"

    @property
    def tags_csv(self) -> str:
        clean = []
        for t in self.tags:
            slug = re.sub(r"[^a-z0-9-]+", "", t.strip().lower())
            if slug and slug not in clean:
                clean.append(slug)
        return ", ".join(clean[:6])

    @property
    def album_color(self) -> str:
        return CATEGORY_META.get(self.category, {}).get("color", "#E6C5CB")

    def to_dict(self) -> dict[str, object]:
        return {
            "category": self.category,
            "target_module": self.target_module,
            "title": self.title,
            "caption": self.caption,
            "description": self.description,
            "tags": self.tags_csv,
            "confidence": round(self.confidence, 2),
            "reason": self.reason,
            "source": self.source,
            "source_label": "Gemini Vision AI" if self.source == "gemini" else "Local Smart Analyzer",
        }


def is_gemini_configured() -> bool:
    return bool(current_app.config.get("GEMINI_API_KEY"))


def _prepare_jpeg_for_ai(raw_bytes: bytes):
    """Normalize an uploaded image into a compact RGB JPEG for fast analysis."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw_bytes)) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        resized = img.copy()
        resized.thumbnail((768, 768), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="JPEG", quality=82, optimize=True)
        return buf.getvalue(), resized


def _parse_json_object(text: str) -> dict | None:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


def _analyze_with_gemini(jpeg_bytes: bytes, hint_title: str = "") -> PhotoAnalysis | None:
    api_key = current_app.config.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = current_app.config.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

    categories_list = ", ".join(f'"{c}"' for c in VALID_CATEGORIES)
    prompt = (
        "You are organizing a personal 2027 digital scrapbook called ROSY DIARY. "
        "Analyze this photograph carefully and classify what kind of memory it is.\n"
        f"Allowed categories (choose exactly one): {categories_list}.\n"
        "Set target_module to \"achievement\" ONLY if the photo shows a certificate, diploma, "
        "degree, award, trophy, medal, or formal accomplishment document; otherwise set it to \"photo\".\n"
        f"User hint (may be blank): {hint_title!r}.\n"
        "Respond strictly with valid JSON containing keys:\n"
        '{"category": string, "target_module": "photo"|"achievement", "title": string (3-6 words), '
        '"caption": string (4-9 warm handwritten-style words), "description": string (1-2 short sentences), '
        '"tags": [3 to 5 short lowercase single words], "confidence": number (0 to 1), '
        '"reason": string (one short sentence explaining why this category fits)}'
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(jpeg_bytes).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=18) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _parse_json_object(text)
        if not parsed:
            return None

        category = str(parsed.get("category", "Cozy Everyday")).strip()
        if category not in CATEGORY_META:
            category = "Cozy Everyday"

        target_module = str(parsed.get("target_module", CATEGORY_META[category]["module"])).strip().lower()
        if target_module not in {"photo", "achievement"}:
            target_module = CATEGORY_META[category]["module"]

        tags = parsed.get("tags")
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        elif not isinstance(tags, list):
            tags = []

        return PhotoAnalysis(
            category=category,
            target_module=target_module,
            title=str(parsed.get("title") or f"{category} Moment").strip()[:120],
            caption=str(parsed.get("caption") or "A memory worth keeping").strip()[:200],
            description=str(parsed.get("description") or "").strip()[:500],
            tags=[str(t) for t in tags][:6],
            confidence=max(0.0, min(1.0, float(parsed.get("confidence", 0.85)))),
            reason=str(parsed.get("reason") or f"Identified as {category} by Gemini Vision AI.").strip()[:220],
            source="gemini",
        )
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError):
        return None


def _analyze_locally(img, filename: str = "", hint_title: str = "") -> PhotoAnalysis:
    """Offline smart analyzer combining filename hints and Pillow pixel features."""
    from PIL import Image, ImageFilter, ImageStat
    scores: dict[str, float] = {cat: 0.0 for cat in VALID_CATEGORIES}
    hint_text = f"{filename} {hint_title}".lower()

    # 1. Strong filename/hint keyword signals
    matched_keyword: tuple[str, str] | None = None
    for cat, keywords in _FILENAME_KEYWORDS.items():
        for kw in keywords:
            if kw in hint_text:
                scores[cat] += 3.0
                if matched_keyword is None:
                    matched_keyword = (cat, kw)

    # 2. Sample down for fast HSV & edge analysis
    sample = img.copy()
    sample.thumbnail((128, 128), Image.Resampling.BILINEAR)
    w, h = sample.size
    pixels = list(sample.get_flattened_data())
    total = max(len(pixels), 1)

    green_count = blue_sky_count = warm_food_count = skin_count = white_paper_count = vivid_count = 0
    for idx, (r, g, b) in enumerate(pixels):
        hue, sat, val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        deg = hue * 360.0
        y = idx // w

        if val > 0.82 and sat < 0.16:
            white_paper_count += 1
        if sat > 0.62 and val > 0.45:
            vivid_count += 1
        # Upper-half sky / ocean blue
        if 185 <= deg <= 245 and sat > 0.22 and val > 0.35:
            blue_sky_count += 1.4 if y < h * 0.55 else 0.7
        # Foliage / blooms green
        if 70 <= deg <= 165 and sat > 0.22 and val > 0.18:
            green_count += 1
        # Warm orange/golden food or sunset hues
        if 15 <= deg <= 50 and sat > 0.35 and val > 0.35:
            warm_food_count += 1
        # Soft portrait skin-tone approximation
        if 5 <= deg <= 38 and 0.18 <= sat <= 0.58 and val > 0.45:
            skin_count += 1

    green_ratio = green_count / total
    blue_ratio = blue_sky_count / total
    warm_ratio = warm_food_count / total
    skin_ratio = skin_count / total
    paper_ratio = white_paper_count / total
    vivid_ratio = vivid_count / total

    # Edge density helps distinguish crisp text/certificate documents
    gray = sample.convert("L")
    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_mean = ImageStat.Stat(edges).mean[0] / 255.0

    # Score visual signals
    if paper_ratio > 0.52 and edge_mean > 0.085:
        scores["Achievements"] += 2.6 + paper_ratio
    if blue_ratio > 0.22:
        scores["Travel & Outdoors"] += 1.9 + blue_ratio * 2.5
    if green_ratio > 0.24:
        scores["Nature & Blooms"] += 2.0 + green_ratio * 2.4
    if warm_ratio > 0.22 and vivid_ratio < 0.45:
        scores["Food & Cafe"] += 1.8 + warm_ratio * 2.0
    if vivid_ratio > 0.34:
        scores["Celebrations"] += 1.8 + vivid_ratio * 2.1
    if skin_ratio > 0.24:
        scores["Friends & Moments"] += 1.6 + skin_ratio * 1.8

    # Gentle fallback baseline for calm neutral photos
    scores["Cozy Everyday"] += 1.15

    best_cat = max(scores, key=scores.get)
    best_score = scores[best_cat]
    total_score = sum(scores.values()) or 1.0
    confidence = min(0.92, max(0.42, best_score / total_score + 0.35))

    templates: dict[str, tuple[str, str, list[str]]] = {
        "Travel & Outdoors": (
            "Outdoor Adventure",
            "Chasing horizons and fresh air",
            ["travel", "outdoors", "scenic"],
        ),
        "Nature & Blooms": (
            "In Full Bloom",
            "A peaceful moment in nature",
            ["nature", "blooms", "calm"],
        ),
        "Celebrations": (
            "Joyful Celebration",
            "Sparkles, smiles, and happy vibes",
            ["celebration", "happy", "party"],
        ),
        "Food & Cafe": (
            "Warm Cafe Moment",
            "Good taste and cozy company",
            ["food", "cafe", "cozy"],
        ),
        "Friends & Moments": (
            "Cherished Smile",
            "People who make life brighter",
            ["moments", "smiles", "memories"],
        ),
        "Achievements": (
            "Proud Milestone",
            "Hard work turned into pride",
            ["achievement", "milestone", "proud"],
        ),
        "Cozy Everyday": (
            "Soft Everyday Moment",
            "Little joys worth remembering",
            ["everyday", "cozy", "2027"],
        ),
    }

    title, caption, tags = templates[best_cat]
    if matched_keyword and matched_keyword[0] == best_cat:
        reason = f"Detected keyword '{matched_keyword[1]}' and matching visual tone for {best_cat}."
    else:
        reason = f"Analyzed color balance, brightness, and scene details to place this in {best_cat}."

    return PhotoAnalysis(
        category=best_cat,
        target_module=CATEGORY_META[best_cat]["module"],
        title=title,
        caption=caption,
        description=reason,
        tags=tags,
        confidence=confidence,
        reason=reason,
        source="local",
    )


def analyze_photo_memory(raw_bytes: bytes, filename: str = "", hint_title: str = "") -> PhotoAnalysis:
    """Analyze photo bytes with Gemini Vision AI if configured, else local analyzer."""
    try:
        jpeg_bytes, img = _prepare_jpeg_for_ai(raw_bytes)
    except Exception:
        return PhotoAnalysis(
            category="Cozy Everyday",
            target_module="photo",
            title=hint_title or "A Special Memory",
            caption="Saved to my 2027 diary",
            tags=["memory", "2027"],
            confidence=0.4,
            reason="Defaulted to Cozy Everyday because image preview could not be analyzed.",
            source="local",
        )

    if current_app.config.get("GEMINI_API_KEY"):
        ai_result = _analyze_with_gemini(jpeg_bytes, hint_title=hint_title)
        if ai_result is not None:
            return ai_result

    return _analyze_locally(img, filename=filename, hint_title=hint_title)


VALID_MOODS = ("happy", "grateful", "calm", "excited", "reflective", "nostalgic", "stressed")

_LANGUAGE_INSTRUCTIONS = {
    "english": "Write the polished journal entry in natural, warm, clear English.",
    "tanglish": "Write the polished journal entry in warm, natural Tanglish (Tamil words written cleanly in English letters).",
    "tamil": "Write the polished journal entry in warm, natural, well-written Tamil script.",
}


@dataclass
class JournalDraft:
    """Structured diary entry generated from casual user notes."""

    title: str = "A Day to Remember"
    mood: str = "happy"
    content: str = ""
    tags: list[str] = field(default_factory=list)
    source: str = "local"  # "gemini" | "local"

    @property
    def tags_csv(self) -> str:
        clean = []
        for t in self.tags:
            slug = re.sub(r"[^a-z0-9-]+", "", t.strip().lower())
            if slug and slug not in clean:
                clean.append(slug)
        return ", ".join(clean[:6])

    def to_dict(self) -> dict[str, object]:
        return {
            "title": self.title,
            "mood": self.mood,
            "content": self.content,
            "tags": self.tags_csv,
            "source": self.source,
            "source_label": "Gemini AI Writer" if self.source == "gemini" else "Smart Formatter",
        }


def _draft_journal_with_gemini(raw_notes: str, language: str = "english", entry_date: str = "") -> JournalDraft | None:
    api_key = current_app.config.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = current_app.config.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    lang_rule = _LANGUAGE_INSTRUCTIONS.get(language.lower(), _LANGUAGE_INSTRUCTIONS["english"])

    prompt = (
        "You are a warm, thoughtful personal diary writer for ROSY DIARY (a 2027 digital scrapbook). "
        "The user will tell you about their day in casual, short, or informal words "
        "(it may be English, Tanglish/Tamil-in-English, or Tamil).\n"
        "Understand their meaning, emotions, and details carefully.\n"
        f"{lang_rule}\n"
        "Write in first person ('I'), keeping it genuine, heartfelt, and grounded ONLY in the facts "
        "and feelings the user shared — do NOT invent events or people they did not mention.\n"
        "Use short, readable paragraphs (optionally a brief `> ` quote line or `- ` highlight bullets "
        "and `**bold**` emphasis on 1-2 meaningful moments; do NOT use raw HTML).\n"
        f"Entry date: {entry_date or 'today'}.\n"
        f"Allowed mood values (choose exactly one): {', '.join(VALID_MOODS)}.\n"
        "Respond strictly with valid JSON containing keys:\n"
        '{"title": string (3-6 warm words), "mood": one allowed mood, '
        '"content": string (polished multi-paragraph diary entry), '
        '"tags": [3 to 5 short lowercase English tags]}\n\n'
        f"User's casual notes:\n{raw_notes}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.45, "responseMimeType": "application/json"},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _parse_json_object(text)
        if not parsed or not parsed.get("content"):
            return None

        mood = str(parsed.get("mood", "happy")).strip().lower()
        if mood not in VALID_MOODS:
            mood = "reflective"

        tags = parsed.get("tags")
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        elif not isinstance(tags, list):
            tags = []

        return JournalDraft(
            title=str(parsed.get("title") or "A Meaningful Day").strip()[:140],
            mood=mood,
            content=str(parsed.get("content") or "").strip(),
            tags=[str(t) for t in tags][:6],
            source="gemini",
        )
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError):
        return None


def _draft_journal_locally(raw_notes: str) -> JournalDraft:
    """Offline fallback formatter when Gemini API is unavailable."""
    cleaned = " ".join((raw_notes or "").strip().split())
    lower = cleaned.lower()
    mood = "reflective"
    for candidate, kws in [
        ("grateful", ("thank", "grateful", "blessed", "nandri")),
        ("excited", ("excited", "awesome", "amazing", "semma", "super", "won", "best")),
        ("happy", ("happy", "fun", "smile", "joy", "good", "nice", "love", "sandhosham")),
        ("calm", ("calm", "peace", "relax", "quiet", "tea", "coffee", "rain")),
        ("nostalgic", ("miss", "remember", "old", "school", "memory")),
        ("stressed", ("stress", "tired", "hard", "sad", "busy", "exam", "tension")),
    ]:
        if any(kw in lower for kw in kws):
            mood = candidate
            break

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\s*,\s*", cleaned) if s.strip()]
    formatted = "\n\n".join(s[:1].upper() + s[1:] + ("" if s[-1] in ".!?" else ".") for s in sentences) or cleaned
    return JournalDraft(
        title="Reflections From Today",
        mood=mood,
        content=formatted,
        tags=["diary", mood, "2027"],
        source="local",
    )


def draft_journal_entry(raw_notes: str, language: str = "english", entry_date: str = "") -> JournalDraft:
    """Turn casual daily thoughts into a polished diary entry."""
    notes = (raw_notes or "").strip()
    if current_app.config.get("GEMINI_API_KEY"):
        draft = _draft_journal_with_gemini(notes, language=language, entry_date=entry_date)
        if draft is not None:
            return draft
    return _draft_journal_locally(notes)
