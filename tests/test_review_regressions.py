"""Regression coverage for the one read-only integration review; no API calls."""
from pathlib import Path
import pytest

from pipeline import editor, run
from test_pipeline import NOW, candidate, item


@pytest.mark.parametrize('title', [
    'Company receives FDA approval for phase II mouse study',
    'Company announces approved phase 1 animal research',
    'Company claims approved preclinical cancer treatment',
])
def test_generic_approval_does_not_admit_early_medical_research(title):
    value = candidate(category='醫', title=title)
    with pytest.raises(ValueError, match='medical_gate_not_supported'):
        editor.validate_items([item(value)], [value])


def test_daily_run_writes_diagnostics_without_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(run, 'load_sources', lambda root: [])
    monkeypatch.setattr(run, 'collect', lambda *args: ([], []))
    monkeypatch.setattr(run, 'render_site', lambda *args: {'html': 'ok'})
    data, _ = run.live_run(tmp_path, no_ai=True, now=NOW)
    assert (tmp_path / 'reports' / 'live-run.json').is_file()
    assert data['meta']['attempted_at'] == '2026-12-08T18:00:00Z'


def test_template_and_js_use_current_attempt_time():
    root = Path(__file__).resolve().parents[1]
    template = (root / 'frontend/templates/index.html.j2').read_text()
    javascript = (root / 'frontend/static/app.js').read_text()
    assert "meta.get('attempted_at') or meta.get('generated_at')" in template
    assert 'meta.attempted_at || meta.generated_at' in javascript
