"""No live API calls in tests; all network boundaries are mocked."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from pipeline import collectors, editor, ownership, render, run

NOW = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)


def model(name="qwen/test:free", **pricing):
    return {"id": name, "pricing": {"prompt": "0", "completion": "0", **pricing},
            "supported_parameters": ["max_tokens", "temperature"], "context_length": 32000}


def source(**changes):
    result = {"id": "reuters", "name": "Reuters via Google News", "category": "經", "region": "global",
              "channel": "google_news", "url": "https://news.google.com/rss/search?q=reuters", "limit": 12,
              "allowed_publishers": [{"name": "Reuters", "domains": ["reuters.com"]}]}
    result.update(changes)
    return result


def candidate(index=0, category="經", **changes):
    value = collectors.make_candidate(source(id="s" + str(index), category=category),
                                      f"Company announces international policy {index}",
                                      "Company announced a policy affecting international trade and regulation.",
                                      f"https://www.reuters.com/story/{index}", NOW)
    value.update(changes)
    return value


def item(c, **changes):
    value = {"id": c["id"], "category": c["category"], "score": 8, "title": "企業公布國際政策調整",
             "summary": "企業公布影響國際貿易與監管的政策。", "why": "國際貿易規則的變化影響跨境企業。",
             "score_reason": "跨境貿易監管的政策調整影響企業營運安排。", "commercial": True,
             "entities": ["Company"], "capital_intent": "可能調整資本配置以應對貿易政策。",
             "evidence_quote": "Company announced a policy affecting international trade and regulation."}
    value.update(changes)
    return value


def snapshot():
    card = editor.validate_items([item(candidate())], [candidate()])[0]
    card["ownership"] = ownership.unresolved()
    value = run.bootstrap(NOW - timedelta(days=2))
    value["cards"] = [card]
    value["meta"].update(last_successful_at="2026-12-06T18:00:00Z", ai_model="qwen/old:free", ai_status="ok", status="ok")
    return value


@pytest.mark.parametrize("value", ["https://localhost/a", "http://127.0.0.1/a", "http://10.0.0.1/a", "https://[::1]/", "file:///etc/passwd", "javascript:alert(1)", "https://user:pass@example.com/a", "https://example.com:444/a", "https://example.com\\@127.0.0.1/a"])
def test_invalid_urls(value):
    assert not collectors.safe_url(value)
    assert not collectors.normalized_url(value)


def test_public_dns_rejects_private(monkeypatch):
    monkeypatch.setattr(collectors.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.0.0.1", 443))])
    assert not collectors.safe_url("https://example.com/a", public=True)


def test_freshness_utc_future_and_missing():
    assert collectors.fresh("2026-12-09T02:00:00+08:00", NOW)
    assert collectors.fresh(NOW - timedelta(hours=48), NOW)
    assert not collectors.fresh(NOW - timedelta(hours=48, seconds=1), NOW)
    assert collectors.fresh(NOW + timedelta(minutes=14), NOW)
    assert not collectors.fresh(NOW + timedelta(minutes=16), NOW)
    assert not collectors.fresh(None, NOW)


def test_dedup_url_and_normalized_headline():
    first = candidate()
    same_url = candidate(1, url=first["url"] + "?utm_source=test", title="Different headline")
    same_title = candidate(2, title=first["title"].upper() + "!!!")
    assert len(collectors.deduplicate([first, same_url, same_title])) == 1


def test_publisher_allowlist_not_query():
    entry = {"link": "https://news.google.com/rss/articles/x", "source": {"title": "Unknown", "href": "https://evil.example"}}
    assert not collectors.publisher_allowed(entry, source())
    entry["source"] = {"title": "Reuters", "href": "https://evil.example"}
    assert not collectors.publisher_allowed(entry, source())
    entry["source"] = {"title": "Reuters", "href": "https://www.reuters.com"}
    assert collectors.publisher_allowed(entry, source())
    entry["source"] = {"title": "Reuters opinion fake", "href": "https://www.reuters.com"}
    assert not collectors.publisher_allowed(entry, source())


def test_rss_stale_truthful(monkeypatch):
    feed = b'<rss version="2.0"><channel><title>Old</title><item><title>Old policy</title><link>https://www.reuters.com/old</link><pubDate>Mon, 01 Dec 2025 10:00:00 GMT</pubDate></item></channel></rss>'
    monkeypatch.setattr(collectors, "http_bytes", lambda *a, **k: feed)
    values, report = collectors.fetch_source(source(channel="rss"), NOW)
    assert values == [] and report["status"] == "stale"
    assert report["latest_published_at"].startswith("2025-")


def test_google_feed_filters_spoofed_publisher(monkeypatch):
    feed = b'<rss version="2.0"><channel><title>Search</title><item><title>Policy - Reuters</title><link>https://news.google.com/rss/articles/x</link><source url="https://evil.example">Reuters</source><pubDate>Tue, 08 Dec 2026 17:00:00 GMT</pubDate></item></channel></rss>'
    monkeypatch.setattr(collectors, "http_bytes", lambda *a, **k: feed)
    values, report = collectors.fetch_source(source(), NOW)
    assert not values and report["rejected_publishers"] == 1


def test_youtube_no_key_no_network(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr(collectors, "http_json", lambda *a, **k: pytest.fail("network call"))
    cards, state = collectors.fetch_source(source(channel="youtube", region="HK", allowed_publishers=[]), NOW)
    assert not cards and state["status"] == "needs_key"


def test_reddit_keeps_social_source_and_no_external_article(monkeypatch):
    response = {"data": {"children": [{"data": {"title": "International policy discussed", "created_utc": NOW.timestamp(), "permalink": "/r/test/comments/x/policy", "url": "https://www.reuters.com/article"}}]}}
    monkeypatch.setattr(collectors, "http_json", lambda *a, **k: response)
    cards, state = collectors.fetch_source(source(channel="reddit", allowed_publishers=[]), NOW)
    assert state["status"] == "ok"
    assert cards[0]["source_type"] == "社交媒體熱話"
    assert cards[0]["url"].startswith("https://www.reddit.com/")


def test_balanced_sampling_not_first_feed():
    values = [candidate(i, category=collectors.CATEGORIES[i % 7], source_id="s" + str(i % 10), region=["HK", "US", "global"][i % 3]) for i in range(250)]
    balanced = collectors.balance_candidates(values)
    assert len(balanced) <= 140
    assert len({c["category"] for c in balanced}) == 7
    assert len({c["source_id"] for c in balanced}) == 10
    assert max(sum(c["category"] == cat for c in balanced) for cat in collectors.CATEGORIES) <= 20


@pytest.mark.parametrize("bad", [model("paid/model"), model(prompt="0.01"), model(image="0.01"), model(completion="-1"), model(web_search="NaN"), {"id": "qwen/x:free", "pricing": {"prompt": "0"}}])
def test_paid_model_and_nonzero_other_prices_rejected(bad):
    assert not editor.model_is_free(bad)
    with pytest.raises(ValueError):
        editor.Editor([bad], key="test")


def test_paid_override_rejected():
    catalog = {"data": [model(), model("paid/model", prompt="0.2")]}
    with pytest.raises(ValueError, match="override"):
        editor.select_models(catalog, "paid/model")
    with pytest.raises(ValueError):
        editor.select_models(catalog, "unknown:free")


def test_model_backup_and_preference():
    models = editor.select_models({"data": [model("a/test:free"), model("qwen/q:free"), model("deepseek/d:free"), model("openrouter/free")]})
    assert [m["id"] for m in models] == ["qwen/q:free", "deepseek/d:free", "openrouter/free"]


@pytest.mark.parametrize("response", ["not json", '{"items":{}}', "```json\n{}\n```extra", "null", '{"items":[]} trailing'])
def test_bad_json(response):
    with pytest.raises(ValueError):
        editor.parse_json_response(response)


def test_fenced_and_bare_json():
    assert editor.parse_json_response('```json\n{"items":[]}\n```') == []
    assert editor.parse_json_response('{"items":[]}') == []


@pytest.mark.parametrize("changes", [{"id": "invented"}, {"score": 11}, {"score": True}, {"category": "wrong"}, {"summary": ""}, {"summary": "English only"}, {"score_reason": "非常重要"}, {"summary": "企業公布新增99999項政策。"}, {"entities": ["Invented Corporation"]}, {"evidence_quote": "not in original"}])
def test_validation_rejects_invented_ids_blanks_scores_facts(changes):
    c = candidate()
    with pytest.raises(ValueError):
        editor.validate_items([item(c, **changes)], [c])


def test_validation_converts_traditional_and_marks_inference():
    c = candidate()
    card = editor.validate_items([item(c, title="企业公布国际政策调整", capital_intent="调整资源配置。")], [c])[0]
    assert card["title"] == "企業公佈國際政策調整"
    assert card["capital_intent"]["text"].startswith("分析推論：可能")
    assert card["capital_intent"]["title"] == "微動作資本意圖"


def test_top2_and_threshold_exact():
    cards = [{"id": str(i), "score": score, "category": "經"} for i, score in enumerate([6, 7, 8, 9, 10])]
    chosen = editor.select_top(cards)
    assert [c["score"] for c in chosen] == [10, 9]
    assert [c["score"] for c in editor.select_top([{ "id": "x", "score": 6, "category": "經"}])] == [6]
    chosen = editor.select_top([
        {"id": "standard", "score": 8, "category": "經"},
        {"id": "fallback-fashion", "score": 5, "category": "Fashion"},
    ])
    assert {c["category"] for c in chosen} == {"經", "Fashion"}


def test_medical_gate_and_policy_exclusion():
    c = candidate(category="醫", title="Mouse study of supplements", snippet="Animal study only")
    assert editor.deterministic_exclude(c)
    with pytest.raises(ValueError):
        editor.validate_items([item(c, evidence_quote="Mouse study of supplements", entities=[])], [c])
    assert not editor.deterministic_exclude(candidate(title="Court regulation of supplements", snippet="Public health policy"))


def test_keyless_editor_does_not_fabricate(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(editor, "http_json", lambda *a, **k: pytest.fail("network call"))
    cards, state = editor.Editor([model()]).classify([candidate()])
    assert cards == [] and state["status"] == "needs_key" and state["attempts"] == []
    assert editor.probe_models([model()])["status"] == "needs_key"


def test_request_uses_zero_price_no_mandatory_response_format(monkeypatch):
    payloads = []
    def fake(url, **kwargs):
        payloads.append(kwargs)
        return {"model": "qwen/test:free", "choices": [{"message": {"content": '{"items":[]}'}}]}
    monkeypatch.setattr(editor, "http_json", fake)
    client = editor.Editor([model()], key="secret-test")
    assert client.request(model(), [{"role": "user", "content": "test"}])
    assert payloads[0]["attempts"] == 1
    assert payloads[0]["payload"]["provider"] == {"max_price": {"prompt": 0, "completion": 0}, "allow_fallbacks": False}
    assert "response_format" not in payloads[0]["payload"]
    assert "secret-test" not in json.dumps(client.attempts)


def test_null_chat_response_fails_safely(monkeypatch):
    monkeypatch.setattr(editor, "http_json", lambda *a, **k: {"model": "qwen/test:free", "choices": [{"message": {"content": None}}]})
    client = editor.Editor([model()], key="test")
    with pytest.raises(ValueError):
        client.request(model(), [])
    assert client.attempts[0]["status"] == "error"


def test_global_request_budget_and_malformed_batches(monkeypatch):
    monkeypatch.setattr(editor, "http_json", lambda *a, **k: {"model": "qwen/test:free", "choices": [{"message": {"content": "bad json"}}]})
    client = editor.Editor([model(), model("a/b:free"), model("c/d:free")], key="test", max_requests=12)
    cards, state = client.classify([candidate(i, category=collectors.CATEGORIES[i % 7]) for i in range(140)])
    assert cards == [] and state["status"] == "error"
    assert len(state["attempts"]) == 12
    assert len(state["errors"]) <= 13


def test_partial_batch_success(monkeypatch):
    calls = []
    def fake(url, **kwargs):
        calls.append(1)
        content = '{"items":[]}' if len(calls) == 1 else "bad json"
        return {"model": "qwen/test:free", "choices": [{"message": {"content": content}}]}
    monkeypatch.setattr(editor, "http_json", fake)
    cards, state = editor.Editor([model()], key="test").classify([candidate(i, category=collectors.CATEGORIES[i % 7]) for i in range(30)])
    assert state["status"] == "partial" and state["successful_batches"] == 1


def test_failure_preserves_snapshot_timestamps_and_cards():
    previous = snapshot()
    data = run.merge_snapshot(previous, [], {"status": "error", "attempts": [], "errors": []}, [], 13, NOW)
    for key in ("date", "generated_at", "last_successful_at", "ai_model"):
        assert data["meta"][key] == previous["meta"][key]
    assert data["cards"] == previous["cards"]
    assert data["meta"]["attempted_at"] == collectors.iso(NOW)
    assert data["meta"]["ai_status"] == "error"


def test_partial_preserves_last_complete_success_timestamp():
    previous = snapshot()
    data = run.merge_snapshot(previous, previous["cards"], {"status": "partial", "attempts": []}, [], 5, NOW)
    assert data["meta"]["last_successful_at"] == previous["meta"]["last_successful_at"]
    assert data["meta"]["generated_at"] == collectors.iso(NOW)


def test_unknown_ownership_never_first_search_result(monkeypatch):
    resolver = ownership.OwnershipResolver()
    monkeypatch.setattr(resolver, "wikidata", lambda **k: {"search": [{"id": "Q1", "label": "Wrong Company"}]})
    result = resolver.resolve("Company")
    assert result["label"] == ownership.UNKNOWN and result["chain"] == []


def wd_entity(label, claims=None):
    return {"labels": {"en": {"value": label}}, "aliases": {}, "claims": claims or {}}


def claim(parent, **changes):
    value = {"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": parent}}}}
    value.update(changes)
    return value


def test_wikidata_p127_investor_not_parent(monkeypatch):
    resolver = ownership.OwnershipResolver()
    monkeypatch.setattr(resolver, "exact_entity", lambda name: "Q1")
    monkeypatch.setattr(resolver, "get_entity", lambda entity_id: wd_entity("Company", {"P127": [claim("Q2")]}))
    result = resolver.resolve("Company")
    assert result["chain"] == ["Company"] and result["label"] == ownership.UNKNOWN


def test_wikidata_chain_single_source_not_ultimate(monkeypatch):
    resolver = ownership.OwnershipResolver(now=NOW)
    entities = {"Q1": wd_entity("Company", {"P749": [claim("Q2")]}), "Q2": wd_entity("Parent")}
    monkeypatch.setattr(resolver, "exact_entity", lambda name: "Q1")
    monkeypatch.setattr(resolver, "get_entity", lambda entity_id: entities[entity_id])
    result = resolver.resolve("Company")
    assert result["status"] == "single_source"
    assert result["chain"] == ["Company", "Parent"]
    assert result["label"] == ownership.UNKNOWN
    assert result["evidence"][0]["as_of"] == ""


def test_wikidata_multiple_and_endtime_deprecated():
    resolver = ownership.OwnershipResolver(now=NOW)
    expired = claim("Q3", qualifiers={"P582": [{"datavalue": {"value": {"time": "+2025-01-01T00:00:00Z"}}}]})
    assert resolver.active_parents(wd_entity("Company", {"P749": [expired, claim("Q4", rank="deprecated")]})) == []


def test_registry_expired_fail_closed(monkeypatch):
    entry = {"name": "Company", "label": "Parent", "ultimate_confirmed": True, "chain": ["Company", "Parent"],
             "official_domains": ["example.com"], "evidence": [{"url": "https://example.com/ownership", "quote": "Company is owned by Parent Corporation", "as_of": "2025-01-01"}]}
    monkeypatch.setattr(ownership, "safe_url", lambda *a, **k: True)
    monkeypatch.setattr(ownership, "http_bytes", lambda *a, **k: b"Changed corporate ownership information")
    resolver = ownership.OwnershipResolver({"entities": [entry]}, NOW)
    assert resolver.resolve("Company")["status"] == "needs_review"
    monkeypatch.setattr(ownership, "http_bytes", lambda *a, **k: entry["evidence"][0]["quote"].encode())
    resolver = ownership.OwnershipResolver({"entities": [entry]}, NOW)
    result = resolver.resolve("Company")
    assert result["status"] == "verified"
    assert result["evidence"][0]["as_of"] == "2025-01-01"
    assert result["evidence"][0]["verified_at"] == collectors.iso(NOW)


def test_registry_url_not_official_and_missing_ultimate(monkeypatch):
    entry = {"name": "Company", "label": "Parent", "chain": ["Company", "Parent"], "official_domains": ["example.com"],
             "evidence": [{"url": "http://127.0.0.1/", "quote": "Company is owned by Parent Corporation", "as_of": "2026-12-01"}]}
    result = ownership.OwnershipResolver({"entities": [entry]}, NOW).resolve("Company")
    assert result["status"] == "needs_review"


def test_ownership_mandatory_when_no_entities():
    card = ownership.OwnershipResolver().attach({"category": "醫", "commercial": False, "entities": []})
    assert card["ownership"]["label"] == ownership.UNKNOWN
    assert set(card["ownership"]) >= {"label", "status", "chain", "evidence"}


def test_render_unsafe_card_url_and_evidence_removed():
    value = snapshot()
    value["cards"][0]["ownership"]["evidence"] = [{"url": "javascript:bad", "quote": "bad", "as_of": ""}]
    cleaned = render.clean_data(value)
    assert cleaned["cards"][0]["ownership"]["evidence"] == []
    value["cards"][0]["url"] = "javascript:alert(1)"
    assert not render.clean_data(value)["cards"]


def test_atomic_outputs_archive_retention(tmp_path):
    value = snapshot()
    value["meta"]["date"] = "2026-12-08"
    render.persist_live(tmp_path, value, archive=True, today=NOW.date())
    old = tmp_path / "data/archive/2026-10-01.json"
    render.atomic_json(old, value)
    render.persist_live(tmp_path, value, today=NOW.date())
    assert not old.exists()
    assert render.load_json(tmp_path / "data/latest.json")["cards"]
    assert len(render.history_from_archive(tmp_path, NOW.date())) == 1
    assert not list((tmp_path / "data").glob(".latest*"))


def test_demo_never_modifies_live_data(tmp_path):
    render.atomic_json(tmp_path / "data/latest.json", snapshot())
    original = (tmp_path / "data/latest.json").read_bytes()
    render.atomic_json(tmp_path / "fixtures/demo.json", snapshot())
    data, output = run.demo_run(tmp_path, NOW)
    assert data["meta"]["mode"] == "demo"
    assert (tmp_path / "data/latest.json").read_bytes() == original
    assert render.load_json(tmp_path / "site/data/latest.json")["meta"]["mode"] == "demo"
    with pytest.raises(ValueError):
        render.persist_live(tmp_path, data)


def test_jinja_render_and_static_copy(tmp_path):
    template = tmp_path / "frontend/templates/index.html.j2"
    template.parent.mkdir(parents=True)
    template.write_text('<p>{{ data.cards[0].title }}</p><p>{{ categories|join("|") }}</p>', encoding="utf-8")
    static = tmp_path / "frontend/static/styles.css"
    static.parent.mkdir(parents=True)
    static.write_text("body {}", encoding="utf-8")
    result = render.render_site(tmp_path, snapshot())
    assert result["html"] == "ok"
    assert (tmp_path / "site/styles.css").read_text() == "body {}"
    assert "文|體|藝|醫|科|經|Fashion" in (tmp_path / "site/index.html").read_text()


def test_no_ai_run_retains_good_snapshot(monkeypatch, tmp_path):
    render.atomic_json(tmp_path / "config/sources.json", {"sources": [source()]})
    render.atomic_json(tmp_path / "data/latest.json", snapshot())
    monkeypatch.setattr(run, "collect", lambda *a, **k: ([candidate()], [{"id": "reuters", "status": "ok"}]))
    monkeypatch.setattr(run, "fetch_catalog", lambda *a, **k: pytest.fail("AI catalog call"))
    data, result = run.live_run(tmp_path, no_ai=True, now=NOW)
    assert data["cards"] == snapshot()["cards"]
    assert data["meta"]["ai_status"] == "skipped"
    assert data["meta"]["generated_at"] == snapshot()["meta"]["generated_at"]


def test_source_probe_keyless_catalog_not_chat(monkeypatch, tmp_path):
    render.atomic_json(tmp_path / "config/sources.json", {"sources": [source()]})
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(run, "collect", lambda *a, **k: ([], [{"id": "reuters", "status": "stale"}]))
    monkeypatch.setattr(run, "fetch_catalog", lambda *a, **k: [model()])
    result = run.probe(tmp_path, now=NOW)
    assert result["model_catalog"]["status"] == "ok"
    assert result["model_probe"]["status"] == "not_requested"
    assert not (tmp_path / "data/latest.json").exists()
    result = run.probe(tmp_path, chat=True, now=NOW)
    assert result["model_probe"]["status"] == "needs_key"


def test_trends_shared_regional_link_does_not_collapse_topics():
    feed = b'<rss version="2.0"><channel><title>HK</title><item><title>Topic One</title><link>https://trends.google.com/trending?geo=HK</link><pubDate>Tue, 08 Dec 2026 17:00:00 GMT</pubDate></item><item><title>Topic Two</title><link>https://trends.google.com/trending?geo=HK</link><pubDate>Tue, 08 Dec 2026 17:00:00 GMT</pubDate></item></channel></rss>'
    cards, _, _ = collectors.rss_candidates(source(channel="trends", allowed_publishers=[]), feed)
    assert len(collectors.deduplicate(cards)) == 2


def test_registry_subject_not_controller_label():
    resolver = ownership.OwnershipResolver({"entities": [{"name": "Subsidiary", "label": "Parent", "aliases": ["Sub"]}]})
    assert resolver.registry_match("Sub") is not None
    assert resolver.registry_match("Parent") is None


def test_partial_without_selected_cards_retains_snapshot():
    previous = snapshot()
    data = run.merge_snapshot(previous, [], {"status": "partial", "attempts": []}, [], 20, NOW)
    assert data["cards"] == previous["cards"]
    assert data["meta"]["generated_at"] == previous["meta"]["generated_at"]


def test_render_score_policy_rejects_invalid_cache():
    value = snapshot()
    value["cards"][0]["score"] = 6
    assert len(render.clean_data(value)["cards"]) == 1
    value["cards"][0]["score"] = True
    assert render.clean_data(value)["cards"] == []


def test_urls_with_keys_redacted():
    result = collectors.redacted_url("https://www.googleapis.com/youtube/v3/videos?key=never-log-this&part=snippet")
    assert "never-log-this" not in result and "REDACTED" in result
