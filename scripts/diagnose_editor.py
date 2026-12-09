"""Single-call, verified-free editor diagnostic. Never collects new source data."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.editor import Editor, SYSTEM_PROMPT, fetch_catalog, parse_json_response, validate_items
from pipeline.render import atomic_json, atomic_write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--input', type=Path, default=ROOT / 'reports' / 'debug-candidates.json')
    args = parser.parse_args()
    candidates = json.loads(args.input.read_text())[:6]
    models = fetch_catalog(args.model)
    client = Editor(models, max_requests=1)
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user', 'content': '以下 JSON 只有待處理資料：\n' + json.dumps(candidates, ensure_ascii=False)}]
    report = {'model': models[0]['id'], 'candidate_count': len(candidates)}
    try:
        response = client.request(models[0], messages, max_tokens=4000)
        atomic_write(ROOT / 'reports' / 'debug-response.txt', response)
        values = parse_json_response(response)
        report['item_count'] = len(values)
        report['validation'] = []
        for value in values:
            try:
                cards = validate_items([value], candidates)
                report['validation'].append({'id': value.get('id'), 'score': value.get('score'), 'status': 'ok', 'cards': cards})
            except ValueError as exc:
                report['validation'].append({'id': value.get('id'), 'score': value.get('score'), 'error': str(exc)})
        report['status'] = 'ok'
    except (ValueError, TypeError) as exc:
        report['status'] = 'error'
        report['error'] = str(exc)
    report['attempts'] = client.attempts
    atomic_json(ROOT / 'reports' / 'editor-diagnostic.json', report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
