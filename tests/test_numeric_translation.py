import json

import pytest

from pipeline.editor import Editor, _numbers, select_top, validate_batch_items, validate_items
from test_pipeline import candidate, item, model


def test_translated_quantities_match_exact_value():
    assert _numbers('about 6 million users') == _numbers('約600萬用戶')
    assert _numbers('more than five million people') == _numbers('超過500萬人')
    assert _numbers('3,600 people') == _numbers('3600人')
    assert _numbers('1.2 billion') == _numbers('12億')
    assert _numbers('May') == _numbers('5月')
    assert _numbers('6 million') != _numbers('60萬')


def test_low_score_does_not_require_unpublished_translation():
    c = candidate()
    assert validate_items([item(c, score=2, title='Noise', capital_intent='N/A')], [c]) == []


def test_batch_keeps_valid_card_when_another_is_unsupported():
    a, b = candidate(0), candidate(1)
    assert a is not None and b is not None
    cards, errors = validate_batch_items([item(a), item(b, summary='企業新增99999項政策。')], [a, b])
    assert [c['id'] for c in cards] == [a['id']]
    assert errors == ['unsupported_numeric_fact']


def test_batch_rejects_all_duplicate_ids_but_keeps_other_card():
    a, b = candidate(0), candidate(1)
    assert a is not None and b is not None
    cards, errors = validate_batch_items([item(a), item(a, score=9), item(b)], [a, b])
    assert [c['id'] for c in cards] == [b['id']]
    assert errors == ['invented_or_duplicate_id'] * 2


@pytest.mark.parametrize('bad_id', [[], {}, None, 'unknown'])
def test_malformed_id_is_rejected_without_type_error(bad_id):
    c = candidate()
    cards, errors = validate_batch_items([item(c, id=bad_id)], [c])
    assert not cards and errors == ['invented_or_duplicate_id']


def test_classifier_records_rejected_card_without_poisoning_batch(monkeypatch):
    a, b = candidate(0), candidate(1)
    assert a is not None and b is not None
    monkeypatch.setattr(Editor, 'request', lambda *args, **kwargs: json.dumps({'items': [item(a), item(b, summary='企業新增99999項政策。')]}))
    cards, state = Editor([model()], key='mock-only').classify([a, b])
    assert [c['id'] for c in cards] == [a['id']]
    assert state['status'] == 'ok' and state['rejected_items'] == 1
    assert state['errors'] == ['unsupported_numeric_fact']


def test_top_selection_never_publishes_duplicate_ids():
    cards = [{'id': 'same', 'category': '經', 'score': 8}, {'id': 'same', 'category': '經', 'score': 9}, {'id': 'other', 'category': '經', 'score': 7}]
    assert [c['id'] for c in select_top(cards)] == ['same', 'other']
