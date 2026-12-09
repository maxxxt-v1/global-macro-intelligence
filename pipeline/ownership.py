"""Ownership evidence is separate from model inference. P127 investors are not parents."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .collectors import FetchError, host_matches, http_bytes, http_json, iso, normalized_headline, parse_date, safe_url, text, utcnow

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
UNKNOWN = "未能確認最終控制方"


def unresolved(status="unresolved", chain=None, evidence=None):
    return {"label": UNKNOWN, "status": status, "chain": chain or [], "evidence": evidence or []}


def load_registry(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {"entities": []}
    except (OSError, ValueError):
        return {"entities": []}


def official_response_text(raw):
    if raw.startswith(b"%PDF-"):
        try:
            with tempfile.TemporaryDirectory(prefix="macroeye-evidence-") as directory:
                path = Path(directory) / "evidence.pdf"
                path.write_bytes(raw)
                result = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, timeout=15, check=True)
                return text(result.stdout.decode("utf-8", errors="replace"), 4 * 1024 * 1024)
        except (OSError, subprocess.SubprocessError):
            raise FetchError("official_pdf_evidence_unreadable") from None
    return text(raw.decode("utf-8", errors="replace"), 4 * 1024 * 1024)


class OwnershipResolver:
    def __init__(self, registry=None, now=None):
        self.registry = registry or {"entities": []}
        self.now = now or utcnow()
        self.cache = {}
        self.response_cache = {}

    def registry_match(self, name):
        normalized = normalized_headline(name)
        entries = self.registry.get("entities", [])
        if isinstance(entries, dict):
            entries = [{"name": key, **value} for key, value in entries.items() if isinstance(value, dict)]
        matches = [e for e in entries if isinstance(e, dict) and normalized in
                   {normalized_headline(e.get("name", "")),
                    *[normalized_headline(a) for a in e.get("aliases", []) if isinstance(a, str)]}]
        return matches[0] if len(matches) == 1 else None

    def verify_registry(self, entry):
        chain = entry.get("chain", [])
        evidence = entry.get("evidence", [])
        if not isinstance(chain, list) or not chain or any(not isinstance(c, str) or not c.strip() for c in chain):
            return unresolved("needs_review")
        if not isinstance(evidence, list) or not evidence:
            return unresolved("needs_review")
        official_domains = entry.get("official_domains", self.registry.get("official_domains", []))
        clean = []
        for proof in evidence:
            if not isinstance(proof, dict):
                return unresolved("needs_review")
            url, quote, as_of = proof.get("url", ""), proof.get("quote", ""), proof.get("as_of", "")
            stamp = parse_date(as_of)
            # Every registry URL must have an explicitly configured official corporate domain.
            if not safe_url(url, public=True) or not host_matches(url, official_domains) or not isinstance(quote, str) or len(quote.strip()) < 12 or not stamp or stamp > self.now:
                return unresolved("needs_review")
            item = {"url": url, "quote": text(quote, 1200), "as_of": as_of}
            if self.now - stamp > timedelta(days=180):
                try:
                    if url not in self.response_cache:
                        host = (urlsplit(url).hostname or "").lower()
                        raw = http_bytes(url, allowed_hosts={host, *["www." + d for d in official_domains], *official_domains})
                        # No article scraping: registry links are official ownership/filing evidence only.
                        self.response_cache[url] = official_response_text(raw)
                    if text(quote) not in self.response_cache[url]:
                        return unresolved("needs_review")
                    item["verified_at"] = iso(self.now)
                except FetchError:
                    return unresolved("needs_review")
            clean.append(item)
        # A terminal node is not automatically an ultimate controller.
        confirmed = entry.get("ultimate_confirmed") is True
        label = text(entry.get("label", ""), 200) if confirmed else UNKNOWN
        if not label or label == UNKNOWN:
            return unresolved("verified_chain_only", chain, clean)
        return {"label": label, "status": "verified", "chain": chain, "evidence": clean}

    def wikidata(self, **params):
        params.update(format="json", origin="*")
        return http_json(WIKIDATA_API + "?" + urlencode(params), allowed_hosts={"www.wikidata.org"})

    def get_entity(self, entity_id):
        if not re.fullmatch(r"Q[1-9]\d*", entity_id):
            raise FetchError("invalid_wikidata_id")
        result = self.wikidata(action="wbgetentities", ids=entity_id, props="labels|aliases|claims", languages="en|zh|zh-hant")
        entity = result.get("entities", {}).get(entity_id)
        if not isinstance(entity, dict) or "missing" in entity:
            raise FetchError("wikidata_entity_missing")
        return entity

    @staticmethod
    def entity_names(entity):
        return [v.get("value", "") for v in entity.get("labels", {}).values()] + [a.get("value", "") for group in entity.get("aliases", {}).values() for a in group]

    @staticmethod
    def entity_label(entity, default=""):
        labels = entity.get("labels", {})
        return next((labels[k].get("value") for k in ("zh-hant", "zh", "en") if labels.get(k, {}).get("value")), default)

    def exact_entity(self, name):
        target = normalized_headline(name)
        matches = set()
        result = self.wikidata(action="wbsearchentities", search=name, language="en", uselang="en", type="item", limit=8)
        for found in result.get("search", []):
            possible = [found.get("label", ""), found.get("match", {}).get("text", ""), *found.get("aliases", [])]
            if target in {normalized_headline(x) for x in possible if isinstance(x, str)} and re.fullmatch(r"Q[1-9]\d*", found.get("id", "")):
                entity = self.get_entity(found["id"])
                if target in {normalized_headline(x) for x in self.entity_names(entity)}:
                    matches.add(found["id"])
        return next(iter(matches)) if len(matches) == 1 else None

    def active_parents(self, entity):
        values = []
        for claim in entity.get("claims", {}).get("P749", []):
            if claim.get("rank") == "deprecated":
                continue
            snak = claim.get("mainsnak", {})
            if snak.get("snaktype") != "value":
                continue
            qualifiers = claim.get("qualifiers", {})
            end_dates = [parse_date(x.get("datavalue", {}).get("value", {}).get("time", "").lstrip("+")) for x in qualifiers.get("P582", [])]
            start_dates = [parse_date(x.get("datavalue", {}).get("value", {}).get("time", "").lstrip("+")) for x in qualifiers.get("P580", [])]
            # Unknown end/start dates are not affirmative evidence of a current relationship.
            if any(t is None or t <= self.now for t in end_dates) or any(t is None or t > self.now for t in start_dates):
                continue
            parent = snak.get("datavalue", {}).get("value", {}).get("id", "")
            if re.fullmatch(r"Q[1-9]\d*", parent):
                values.append((parent, claim))
        return values

    def claim_evidence(self, child, parent, claim, child_id):
        quote = f"Wikidata P749：{child} → {parent}（社群維護的母公司關係，非最終控制證明）"
        evidence = [{"url": f"https://www.wikidata.org/wiki/{child_id}", "quote": quote, "as_of": "", "fetched_at": iso(self.now)}]
        for reference in claim.get("references", [])[:5]:
            snaks = reference.get("snaks", {})
            as_of = ""
            for snak in snaks.get("P813", []):
                raw = snak.get("datavalue", {}).get("value", {}).get("time", "").lstrip("+")
                stamp = parse_date(raw)
                if stamp:
                    as_of = iso(stamp)
            for snak in snaks.get("P854", []):
                url = snak.get("datavalue", {}).get("value", "")
                if safe_url(url):
                    # Reference is cited, never fetched as a model-driven URL.
                    evidence.append({"url": url, "quote": quote + "；原條目列出的參考來源，未獨立核實", "as_of": as_of})
        return evidence

    def resolve(self, name):
        key = normalized_headline(name)
        if not key:
            return unresolved()
        if key in self.cache:
            return self.cache[key]
        entry = self.registry_match(name)
        if entry:
            result = self.verify_registry(entry)
        else:
            try:
                entity_id = self.exact_entity(name)
                if not entity_id:
                    result = unresolved()
                else:
                    chain, evidence, visited = [], [], set()
                    status = "single_source"
                    # Follow at most four parent edges; never infer terminal-node control.
                    for depth in range(5):
                        if entity_id in visited:
                            status = "needs_review"
                            break
                        visited.add(entity_id)
                        entity = self.get_entity(entity_id)
                        label = self.entity_label(entity, entity_id)
                        chain.append(label)
                        parents = self.active_parents(entity)
                        parent_ids = {p for p, _ in parents}
                        if len(parent_ids) > 1:
                            status = "ambiguous"
                            break
                        if not parents or depth == 4:
                            break
                        parent_id, claim = parents[0]
                        parent_entity = self.get_entity(parent_id)
                        parent_label = self.entity_label(parent_entity, parent_id)
                        evidence.extend(self.claim_evidence(label, parent_label, claim, entity_id))
                        entity_id = parent_id
                    result = unresolved(status, chain, evidence)
            except (FetchError, ValueError, TypeError, KeyError, AttributeError):
                result = unresolved("lookup_error")
        self.cache[key] = result
        return result

    def attach(self, card):
        needed = card.get("commercial") is True or card.get("category") in {"科", "經", "醫"}
        entities = card.get("entities", [])
        if needed and entities:
            results = [self.resolve(e) for e in entities[:3]]
            # Separate entities must not be presented as a single invented ownership chain.
            card["ownership"] = results[0]
            if len(results) > 1:
                card["ownership"]["other_entities"] = [{"entity": e, **r} for e, r in zip(entities[1:3], results[1:])]
        else:
            card["ownership"] = unresolved() if needed else {"label": "不適用", "status": "not_applicable", "chain": [], "evidence": []}
        return card
