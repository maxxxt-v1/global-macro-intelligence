import copy

import pytest

from pipeline.render import atomic_json, load_json
from scripts.render_snapshot import snapshot_for_render
from test_pipeline import snapshot


def test_newer_partial_remains_site_only(tmp_path):
    durable = snapshot()
    durable['meta']['attempted_at'] = '2026-12-08T17:00:00Z'
    partial = copy.deepcopy(durable)
    partial['meta'].update(ai_status='partial', attempted_at='2026-12-08T18:00:00Z')
    atomic_json(tmp_path / 'data/latest.json', durable)
    atomic_json(tmp_path / 'site/data/latest.json', partial)
    assert snapshot_for_render(tmp_path)['meta']['ai_status'] == 'partial'
    assert load_json(tmp_path / 'data/latest.json') == durable


def test_demo_cannot_replace_durable_live_snapshot(tmp_path):
    durable = snapshot()
    demo = copy.deepcopy(durable)
    demo['meta'].update(mode='demo', ai_status='partial', attempted_at='2026-12-09T18:00:00Z')
    atomic_json(tmp_path / 'data/latest.json', durable)
    atomic_json(tmp_path / 'site/data/latest.json', demo)
    assert snapshot_for_render(tmp_path) == durable


def test_demo_durable_snapshot_is_rejected(tmp_path):
    data = snapshot()
    data['meta']['mode'] = 'demo'
    atomic_json(tmp_path / 'data/latest.json', data)
    with pytest.raises(SystemExit):
        snapshot_for_render(tmp_path)
