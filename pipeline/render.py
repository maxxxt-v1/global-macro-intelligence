"""Atomic file rendering; demo output never touches durable live snapshots."""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from .collectors import CATEGORIES, normalized_headline, normalized_url, parse_date, safe_url, text
from .editor import FALLBACK_SCORE
from .ownership import unresolved


def atomic_write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            if not content.endswith("\n"):
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_json(path, data):
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def clean_data(value):
    """Do not let cached/demo/model-influenced links create executable hrefs."""
    data = copy.deepcopy(value)
    cards = []
    for card in data.get("cards", []):
        if not isinstance(card, dict) or card.get("category") not in CATEGORIES or not safe_url(card.get("url", "")):
            continue
        score = card.get("score")
        if isinstance(score, bool) or not isinstance(score, int) or not FALLBACK_SCORE <= score <= 10:
            continue
        if card.get("source_type") not in {"官方權威媒體", "社交媒體熱話"} or not parse_date(card.get("published_at")):
            continue
        for key in ("title", "summary", "why", "source_name"):
            card[key] = text(card.get(key, ""), 1500)
        if any(not card[key] or not re.search(r"[\u3400-\u9fff]", card[key]) for key in ("title", "summary", "why")):
            continue
        if data.get("meta", {}).get("mode") == "live" and (not card.get("score_reason") or not re.search(r"[\u3400-\u9fff]", str(card["score_reason"]))):
            continue
        ownership = card.get("ownership")
        if not isinstance(ownership, dict):
            ownership = unresolved()
        ownership.setdefault("label", "未能確認最終控制方")
        ownership.setdefault("status", "unresolved")
        ownership.setdefault("chain", [])
        ownership["evidence"] = [{"url": e["url"], "quote": text(e.get("quote", ""), 1500), "as_of": text(e.get("as_of", ""), 100),
                                  **({"verified_at": e["verified_at"]} if e.get("verified_at") else {})}
                                 for e in ownership.get("evidence", []) if isinstance(e, dict) and safe_url(e.get("url", ""))]
        card["ownership"] = ownership
        intent = card.get("capital_intent", {})
        if not isinstance(intent, dict):
            intent = {"text": text(intent)}
        intent.setdefault("text", "分析推論：可能涉及資源配置或市場定位。")
        intent["text"] = text(intent["text"], 700)
        intent["status"] = "inference"
        intent["title"] = "微動作資本意圖"
        if not intent["text"].startswith("分析推論"):
            intent["text"] = "分析推論：" + text(intent["text"])
        card["capital_intent"] = intent
        cards.append(card)
    counts, urls, titles, selected = {}, set(), set(), []
    for card in sorted(cards, key=lambda c: -c["score"]):
        category = card["category"]
        url, title = normalized_url(card["url"]), normalized_headline(card["title"])
        if counts.get(category, 0) >= 2 or url in urls or title in titles:
            continue
        counts[category] = counts.get(category, 0) + 1
        urls.add(url)
        titles.add(title)
        selected.append(card)
    data["cards"] = sorted(selected, key=lambda c: (CATEGORIES.index(c["category"]), -c["score"]))
    data.setdefault("meta", {})["selected_count"] = len(selected)
    data["meta"]["selection_policy"] = {"minimum_score": 7, "fallback_score": FALLBACK_SCORE, "per_category_limit": 2, "freshness_hours": 48, "future_tolerance_minutes": 15}
    data.setdefault("sources", [])
    data.setdefault("history", [])
    return data


def history_from_archive(root, today=None):
    today = today or date.today()
    history = []
    for path in sorted((Path(root) / "data" / "archive").glob("????-??-??.json"), reverse=True):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if today - timedelta(days=29) <= day <= today:
            value = load_json(path, {})
            if isinstance(value, dict) and value.get("meta", {}).get("mode") == "live":
                history.append({"date": day.isoformat(), "count": len(value.get("cards", [])), "url": "data/" + path.name})
    return history[:30]


def persist_live(root, data, *, archive=False, today=None):
    if data.get("meta", {}).get("mode") != "live":
        raise ValueError("demo_must_not_write_durable_live_data")
    root = Path(root)
    today = today or date.today()
    atomic_json(root / "data" / "latest.json", data)
    day = data.get("meta", {}).get("date", "")
    if archive and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        atomic_json(root / "data" / "archive" / (day + ".json"), data)
    cutoff = today - timedelta(days=29)
    for path in (root / "data" / "archive").glob("????-??-??.json"):
        try:
            if date.fromisoformat(path.stem) < cutoff:
                path.unlink()
        except ValueError:
            continue


def render_site(root, data):
    root = Path(root)
    data = clean_data(data)
    site = root / "site"
    atomic_json(site / "data" / "latest.json", data)
    day = data.get("meta", {}).get("date", "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        atomic_json(site / "data" / (day + ".json"), data)
    atomic_json(site / "data" / "history.json", data.get("history", []))
    # Copy retained archive files so history URLs resolve; demo does not expose live archives.
    if data.get("meta", {}).get("mode") == "live":
        for entry in data.get("history", []):
            name = entry.get("date", "")
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", name):
                archived = load_json(root / "data" / "archive" / (name + ".json"))
                if archived:
                    atomic_json(site / "data" / (name + ".json"), clean_data(archived))
    # Remove obsolete dated site snapshots but never delete unrelated frontend files.
    retained = {entry.get("date") for entry in data.get("history", [])} | {day}
    for path in (site / "data").glob("????-??-??.json"):
        if path.stem not in retained:
            path.unlink()
    templates = root / "frontend" / "templates"
    template = templates / "index.html.j2"
    result = {"json": "ok", "html": "missing_template"}
    if template.exists():
        environment = Environment(loader=FileSystemLoader(str(templates)), autoescape=select_autoescape(["html", "xml", "j2"], default=True), undefined=StrictUndefined)
        markup = environment.get_template("index.html.j2").render(data=data, categories=CATEGORIES)
        atomic_write(site / "index.html", markup)
        result["html"] = "ok"
    static = root / "frontend" / "static"
    if static.is_dir():
        for source in static.rglob("*"):
            if source.is_file() and not source.is_symlink() and not any(p.is_symlink() for p in source.parents if p != static.parent):
                destination = site / source.relative_to(static)
                destination.parent.mkdir(parents=True, exist_ok=True)
                fd, temporary = tempfile.mkstemp(dir=destination.parent, prefix=".asset.")
                os.close(fd)
                try:
                    shutil.copyfile(source, temporary)
                    os.replace(temporary, destination)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
    return result
