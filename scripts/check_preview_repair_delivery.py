"""Verify the local links and paired evidence in the repair reports."""
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote
import xml.etree.ElementTree as ET

from PIL import Image

from controlstresslab.experiment import atomic_json
from study_preview_repair import MARGIN, ROOT, read, sha


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = set()

    def handle_starttag(self, tag, attrs):
        for name, path in attrs:
            if name in ('href', 'src') and path and not path.startswith('#'):
                self.refs.add(unquote(path))


def verify(root):
    pages = [root/'report.html']
    if (root/'replay.html').is_file():
        pages.append(root/'replay.html')
    refs = Links()
    for page in pages:
        html = page.read_text(encoding='utf-8')
        refs.feed(html)
        if page.name == 'replay.html':
            data = json.loads(html.split('const data=', 1)[1].split(';\n', 1)[0])
            for row in data:
                for arm in ('old', 'new'):
                    item = row[arm]
                    trace = Path(item['trace'])
                    refs.refs.add(trace.as_posix())
                    refs.refs.add(trace.with_name('observer.csv').as_posix())
                    assert len(item['error']) == 601
                    assert len(item['applied']) == len(item['estimate']) == 600
                    assert abs(sum(item['squared_error_m2_s']) / 11.5 / .25 - item['nrmse']**2) < 1e-12
    figures = 0
    for ref in refs.refs:
        path = root/ref
        assert path.is_file(), path
        if path.suffix == '.png':
            assert path.with_suffix('.svg').is_file()
            with Image.open(path) as im:
                assert im.width >= 1200
                im.verify()
            ET.parse(path.with_suffix('.svg'))
            figures += 1
    analysis = read(root/'analysis.json')
    for phase, record in analysis['phases'].items():
        assert record['independent_audit'] and record['runs'] == record['expected']
        for kind in ('plan', 'results'):
            assert sha(root/phase/(kind+'.json')) == record[kind+'_sha256']
    return dict(links=len(refs.refs), figure_pairs=figures, pages={p.name: sha(p) for p in pages},
                phases=analysis['phases'])


def main():
    if not __debug__:
        raise RuntimeError('Run without -O for integrity tests')
    reports = {}
    for i in range(1, 5):
        root = ROOT/f'outputs/preview-repair-{i:02d}'
        reports[root.name] = verify(root)
        print(root.name, reports[root.name]['links'], 'links,', reports[root.name]['figure_pairs'], 'figure pairs')
    selection = root/'frozen/selection.json'
    receipt = read(root/'frozen/validation-receipt.json')
    assert receipt['frozen_selection_sha256'] == sha(selection)
    regression = read(root/'regression/results.json')
    by_input = {r['input_sha256']:r for r in regression}
    old = read(MARGIN/'results.json')
    assert all(by_input[r['input_sha256']]['passed'] for r in old)
    repaired = {r['case_index']: dict(before=r['nrmse'], after=by_input[r['input_sha256']]['nrmse'])
                for r in old if not r['passed']}
    assert set(repaired) == {55,62,91}
    atomic_json(root/'delivery-checks.json', dict(reports=reports, repaired=repaired,
                validation_sha256=sha(root/'frozen/validation-receipt.json'), checks_passed=True,
                performance_passed=receipt['finite_study_passed']))


if __name__ == '__main__':
    main()
