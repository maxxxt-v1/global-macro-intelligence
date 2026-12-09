"""CLI: python -m pipeline.run [--probe|--probe-models|--no-ai|--demo].

Regular live mode collects public candidates and invokes only live zero-priced models.
--no-ai performs collection without classification and keeps the last good cards.
--probe writes source/catalog diagnostics, never snapshots; --probe-models makes up to
three minimal free chat calls only when the environment key exists. --demo renders
fixtures/demo.json to site only. --source ID may narrow network checks during testing.
"""
from __future__ import annotations

import argparse
import copy
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from .collectors import CATEGORIES, FetchError, collect, iso, utcnow
from .editor import Editor, fetch_catalog, probe_models
from .ownership import OwnershipResolver, load_registry
from .render import atomic_json, clean_data, history_from_archive, load_json, persist_live, render_site


NOTICES = {
    "needs_key": "未設定 OPENROUTER_API_KEY；本次未進行 AI 編輯，保留上次成功快照。",
    "skipped": "本次為 --no-ai 資料源檢查；未生成新新聞卡，保留上次成功快照。",
    "error": "本次 AI 編輯未成功；保留上次成功快照，來源診斷反映本次檢查。",
    "partial": "部分 AI 批次成功；本頁為部分更新，上次完整成功時間不變。",
    "no_candidates": "本次沒有符合 48 小時時效的候選；保留上次成功快照。",
    "ok": "正常保留全球重要性達 7 分的新聞；若分類沒有高分項目，補入 5–6 分備援，每領域最多兩則。社交熱話是地區或社群樣本。",
}


def load_sources(root):
    config = load_json(Path(root) / "config" / "sources.json", {})
    sources = config.get("sources", []) if isinstance(config, dict) else []
    if not isinstance(sources, list):
        raise ValueError("invalid_sources_config")
    ids = set()
    for source in sources:
        if not isinstance(source, dict) or not all(k in source for k in ("id", "name", "url", "category", "region", "channel", "allowed_publishers")):
            raise ValueError("invalid_source_config")
        if source["id"] in ids or source["category"] not in CATEGORIES:
            raise ValueError("duplicate_source_or_invalid_category")
        ids.add(source["id"])
    return sources


def bootstrap(now):
    return {"meta": {"date": now.astimezone(ZoneInfo("Asia/Hong_Kong")).date().isoformat(),
                     "generated_at": iso(now), "last_successful_at": None, "mode": "live", "ai_status": "needs_key",
                     "ai_model": None, "status": "unavailable", "notice": "尚未取得成功的即時快照。",
                     "candidate_count": 0, "selected_count": 0}, "cards": [], "sources": [], "history": []}


def merge_snapshot(previous, cards, ai_state, sources, candidate_count, now):
    previous = previous if isinstance(previous, dict) and previous.get("meta", {}).get("mode") == "live" else bootstrap(now)
    data = copy.deepcopy(previous)
    meta = data.setdefault("meta", {})
    status = ai_state["status"]
    success = status == "ok" or (status == "partial" and bool(cards))
    if success:
        data["cards"] = cards
        meta["date"] = now.astimezone(ZoneInfo("Asia/Hong_Kong")).date().isoformat()
        meta["generated_at"] = iso(now)
        used = [a["model"] for a in ai_state.get("attempts", []) if a.get("status") == "ok"]
        meta["ai_model"] = ", ".join(dict.fromkeys(used)) or meta.get("ai_model")
        if status == "ok":
            meta["last_successful_at"] = iso(now)
            meta["last_successful_ai_state"] = copy.deepcopy(ai_state)
    # Failed/keyless runs retain snapshot date, generation time, cards and successful model.
    meta.update(mode="live", ai_status=status, attempted_at=iso(now), candidate_count=candidate_count,
                selected_count=len(data.get("cards", [])), ai_details=ai_state,
                status="ok" if status == "ok" else "partial" if status == "partial" else "retained" if data.get("cards") else "unavailable",
                notice=NOTICES.get(status, NOTICES["error"]))
    if status == "ok" and any(s["status"] != "ok" for s in sources):
        meta["status"] = "degraded"
        meta["notice"] += " 部分資料源陳舊、失敗或需要金鑰，詳見來源狀態。"
    if not data.get("cards") and status not in {"ok", "partial"}:
        meta["notice"] += " 尚無可保留的成功新聞卡；本頁不使用示例冒充即時資料。"
    data["sources"] = sources
    return clean_data(data)


def live_run(root, *, no_ai=False, source_ids=None, model_override=None, now=None):
    root, now = Path(root), now or utcnow()
    sources = load_sources(root)
    if source_ids:
        sources = [s for s in sources if s["id"] in source_ids]
    candidates, reports = collect(sources, now)
    print(f"Collected {len(candidates)} bounded fresh candidates from {len(reports)} sources.", flush=True)
    previous = load_json(root / "data" / "latest.json")
    if no_ai:
        cards, state = [], {"status": "skipped", "attempts": [], "errors": [], "batch_count": 0, "successful_batches": 0}
    elif not os.environ.get("OPENROUTER_API_KEY"):
        cards, state = [], {"status": "needs_key", "attempts": [], "errors": ["OPENROUTER_API_KEY_missing"], "batch_count": 0, "successful_batches": 0}
    else:
        try:
            settings = load_json(root / "config" / "editor.json", {})
            if not isinstance(settings, dict):
                settings = {}
            override = model_override or settings.get("model_override") or os.environ.get("OPENROUTER_MODEL")
            models = fetch_catalog(override)
            cards, state = Editor(models, max_requests=min(int(settings.get("max_requests", 12)), 12)).classify(candidates)
        except (FetchError, ValueError, TypeError):
            cards, state = [], {"status": "error", "attempts": [], "errors": ["catalog_or_free_model_configuration_failed"], "batch_count": 0, "successful_batches": 0}
    print(f"AI status: {state['status']}; chat attempts: {len(state.get('attempts', []))}.", flush=True)
    if state["status"] in {"ok", "partial"}:
        resolver = OwnershipResolver(load_registry(root / "config" / "ownership.json"), now)
        cards = [resolver.attach(card) for card in cards]
    data = merge_snapshot(previous, cards, state, reports, len(candidates), now)
    today = now.astimezone(ZoneInfo("Asia/Hong_Kong")).date()
    if state["status"] == "ok":
        persist_live(root, data, archive=True, today=today)
    elif state["status"] != "partial":
        # Metadata/diagnostics may update, but failed runs cannot replace good cards.
        persist_live(root, data, archive=False, today=today)
    # Partial snapshots are site-only: durable latest remains the complete last success.
    data["history"] = history_from_archive(root, today)
    if state["status"] != "partial":
        persist_live(root, data, archive=False, today=today)
    result = render_site(root, data)
    atomic_json(root / "reports" / "live-run.json", {
        "generated_at": iso(now), "snapshot_date": data["meta"]["date"],
        "last_successful_at": data["meta"].get("last_successful_at"),
        "sources": reports, "candidate_count": len(candidates),
        "selected_count": len(data.get("cards", [])), "ai_state": state,
        "status": data["meta"]["status"], "render": result,
    })
    return data, result


def probe(root, *, chat=False, source_ids=None, model_override=None, now=None):
    root, now = Path(root), now or utcnow()
    sources = load_sources(root)
    if source_ids:
        sources = [s for s in sources if s["id"] in source_ids]
    # --probe-models alone avoids unnecessary feed traffic.
    candidates, reports = ([], []) if chat else collect(sources, now)
    catalog_report = {"status": "error", "models": [], "error": ""}
    models = []
    try:
        models = fetch_catalog(model_override)
        catalog_report.update(status="ok" if models else "error", models=[m["id"] for m in models],
                              error="" if models else "no_live_zero_price_model")
    except (FetchError, ValueError, TypeError):
        catalog_report["error"] = "catalog_or_zero_price_selection_failed"
    report = {"generated_at": iso(now), "sources": reports, "candidate_count": len(candidates), "model_catalog": catalog_report}
    if chat:
        report["model_probe"] = probe_models(models)
        output = root / "reports" / "model-probe.json"
    else:
        report["model_probe"] = {"status": "not_requested", "note": "Public catalog only; no chat request was made."}
        output = root / "reports" / "source-probe.json"
    atomic_json(output, report)
    return report


def demo_run(root, now=None):
    root, now = Path(root), now or utcnow()
    fixture = load_json(root / "fixtures" / "demo.json")
    if not isinstance(fixture, dict) or not isinstance(fixture.get("cards"), list):
        raise ValueError("demo_fixture_missing_or_invalid")
    data = clean_data(fixture)
    meta = data.setdefault("meta", {})
    meta.setdefault("date", now.astimezone(ZoneInfo("Asia/Hong_Kong")).date().isoformat())
    meta.setdefault("generated_at", iso(now))
    meta.update(mode="demo", status="demo", ai_status="demo", ai_model="fixture (no API call)",
                attempted_at=iso(now), last_successful_at=None, candidate_count=0, selected_count=len(data["cards"]),
                notice="示例資料，並非即時新聞或真實排名；不會覆寫持久即時快照。")
    data["history"] = []
    return data, render_site(root, data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--probe", action="store_true", help="Probe all configured public sources and the keyless live model catalog; reports only.")
    mode.add_argument("--probe-models", action="store_true", help="At most three minimal free chat calls if key is present; otherwise needs_key.")
    mode.add_argument("--no-ai", action="store_true", help="Collect sources without AI and preserve last good cards.")
    mode.add_argument("--demo", action="store_true", help="Render fixtures/demo.json to site; never write data/.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--source", action="append", default=[], help="Limit source collection to this configured ID; repeatable.")
    parser.add_argument("--model", help="Prefer a model only if live catalog verifies its :free ID and all prices are zero.")
    args = parser.parse_args(argv)
    try:
        if args.source:
            known = {s["id"] for s in load_sources(args.root)}
            if set(args.source) - known:
                parser.error("unknown --source ID")
        if args.probe or args.probe_models:
            report = probe(args.root, chat=args.probe_models, source_ids=set(args.source), model_override=args.model)
            print("Probe complete; diagnostics written under reports/ (no snapshots changed).", flush=True)
            return 0 if report["model_catalog"]["status"] == "ok" and (not args.probe_models or report["model_probe"]["status"] == "ok") else 2
        if args.demo:
            data, rendered = demo_run(args.root)
        else:
            data, rendered = live_run(args.root, no_ai=args.no_ai, source_ids=set(args.source), model_override=args.model)
        print(f"Rendered mode={data['meta']['mode']} cards={len(data['cards'])} html={rendered['html']}", flush=True)
        return 0
    except (ValueError, OSError):
        print("Pipeline stopped: invalid configuration/fixture or output filesystem error; no secret details logged.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
