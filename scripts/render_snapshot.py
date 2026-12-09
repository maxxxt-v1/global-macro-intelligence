"""Rebuild the static UI from the saved live snapshot, with no API calls."""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.collectors import parse_date, utcnow
from pipeline.render import load_json, render_site
from pipeline.run import bootstrap


def snapshot_for_render(root: Path) -> dict:
    data = load_json(root / 'data' / 'latest.json', bootstrap(utcnow()))
    if not isinstance(data, dict) or not isinstance(data.get('meta'), dict) or data['meta'].get('mode') != 'live':
        raise SystemExit('Refusing to present demo data as a live snapshot.')
    partial = load_json(root / 'site' / 'data' / 'latest.json', {})
    meta = partial.get('meta', {}) if isinstance(partial, dict) else {}
    if not isinstance(meta, dict):
        meta = {}
    attempted = parse_date(meta.get('attempted_at'))
    durable_attempt = parse_date(data.get('meta', {}).get('attempted_at') or data.get('meta', {}).get('generated_at'))
    if isinstance(partial, dict) and meta.get('mode') == 'live' and meta.get('ai_status') == 'partial' and attempted and (not durable_attempt or attempted > durable_attempt):
        return partial
    return data


def main():
    data = snapshot_for_render(ROOT)
    result = render_site(ROOT, data)
    for source, destination in [('README.md', 'README.md'), ('fixtures/demo.json', 'demo.json')]:
        path = ROOT / source
        if path.is_file():
            shutil.copyfile(path, ROOT / 'site' / destination)
    (ROOT / 'site' / '.nojekyll').touch()
    print('Saved live snapshot rendered:', result['html'])


if __name__ == '__main__':
    main()
