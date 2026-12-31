import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const renderer = fileURLToPath(new URL('../render-skycatcher.py', import.meta.url));
const site = fileURLToPath(new URL('../../', import.meta.url));
test('remote SSTV manifest validates distinct images, approved fields, provenance, and safe paths', () => {
  const script = String.raw`
import copy, importlib.util, json, pathlib, shutil, sys, tempfile
spec = importlib.util.spec_from_file_location('renderer', sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
site = pathlib.Path(sys.argv[2])
original = json.loads((site/'sstv/remote/captures.json').read_text())
def reject(f):
    try: f()
    except (ValueError, TypeError): return
    raise AssertionError('expected invalid manifest rejection')
with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    dest = root/'sstv/remote'
    shutil.copytree(site/'sstv/remote', dest)
    manifest = dest/'captures.json'
    def write(data): manifest.write_text(json.dumps(data), encoding='utf-8')
    def mutate(fn):
        data = copy.deepcopy(original); fn(data); write(data)
        reject(lambda: m.remote_sstv_events(root))
        write(original)
    events = m.remote_sstv_events(root)
    assert len(events) == len(original['events'])
    expected_ids = {r['id'] for e in original['events'] for r in e['captures']}
    assert {r['id'] for e in events for r in e['rows']} == expected_ids
    assert len(expected_ids) == sum(len(e['rows']) for e in events)
    assert any(r['id'] == 'qo100-2026-12-26-05' and r['title'] == 'Silent Night' for e in events for r in e['rows'])
    for row in events[0]['rows']:
        assert row['src'].startswith('/sstv/remote/images/')
        assert row['remote'] is True and (row['width'], row['height']) == (320, 256)
    mutate(lambda d: d['events'].append(copy.deepcopy(d['events'][0])))
    mutate(lambda d: d['events'][0]['captures'].append(copy.deepcopy(d['events'][0]['captures'][0])))
    mutate(lambda d: d['events'][0]['captures'][0].update(id='../private'))
    mutate(lambda d: d['events'][0].update(capture_date='2026-12-26T10:34:55Z'))
    mutate(lambda d: d['events'][0].update(receiver='https://evil.invalid'))
    mutate(lambda d: d['events'][0].update(frequency_hz='10489615000'))
    mutate(lambda d: d['events'][0].update(raw_audio='private.wav'))
    mutate(lambda d: d['events'][0]['captures'][0].update(path='private.png'))
    mutate(lambda d: d['events'][0]['captures'][0].update(title='\nprivate'))
    rid = events[0]['rows'][0]['id']
    reject(lambda: m.remote_sstv_events(root, [rid]))
    raw = manifest.read_text()
    manifest.write_text(raw.replace('"schema": 1', '"schema": 1, "schema": 1'))
    reject(lambda: m.remote_sstv_events(root)); write(original)
    extra = dest/'images/unlisted.png'; extra.write_bytes(b'not an image')
    reject(lambda: m.remote_sstv_events(root)); extra.unlink()
    images = [dest/'images'/ (r['id']+'.png') for r in events[0]['rows']]
    before = images[1].read_bytes()
    images[1].write_bytes(images[0].read_bytes())
    reject(lambda: m.remote_sstv_events(root)); images[1].write_bytes(before)
    images[1].unlink(); reject(lambda: m.remote_sstv_events(root))
    images[1].symlink_to(images[0]); reject(lambda: m.remote_sstv_events(root))
    images[1].unlink(); images[1].write_bytes(before)
    assert sum(len(e['rows']) for e in m.remote_sstv_events(root)) == len(expected_ids)
print('remote manifest verified')
`;
  assert.match(execFileSync('python3', ['-B','-c',script,renderer,site], {encoding:'utf8'}), /verified/);
});

test('generated remote archive has distinct source navigation, canonical and direct image paths; local archive stays separate and homepage includes remote provenance', () => {
  const script = String.raw`
import importlib.util, pathlib, re, sys
spec=importlib.util.spec_from_file_location('renderer',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
site=pathlib.Path(sys.argv[2]); pages=m.render(site)
local, overlay=m.sstv_rows(site)
remote=m.remote_sstv_events(site,[row['id'] for row in local])
local_count=len(local); remote_count=sum(len(e['rows']) for e in remote)
h=lambda name:pages[name].decode()
home=h('index.html'); loc=h('sstv/index.html'); rem=h('sstv/remote/index.html')
assert loc.count('<article class="card">')==local_count
assert rem.count('<article class="card">')==remote_count
assert home.count('<article class="card">')==4
assert overlay is not None and f'src="{overlay["src"]}"' in home
assert '/sstv/remote/images/' not in loc
# Homepage includes each available reception type for a common date.
expected=m.recent_captures(local+m.hrpt_rows(site)+m.weather_rows(site)+m.curated_lrpt_rows(site)+[r for e in remote for r in e['rows']])
assert len(expected)==4
for row in expected:
    assert home.count(f'src="{m.versioned_base(row["src"],m.coastline_catalog(site).get(row["src"].lstrip("/")))}"')>=1
assert ('· Remote reception' in home) == any(row.get('remote') for row in expected)
for row in expected:
    if row.get('remote'):
        assert f'{m.escape(row["satellite"], quote=True)} · {m.escape(row["mode"], quote=True)} · Remote reception' in home
# Check remote card provenance independently of whatever dates lead the archive.
remote_example=remote[0]['rows'][0]
assert f'{m.escape(remote_example["satellite"] ,quote=True)} · {m.escape(remote_example["mode"] ,quote=True)} · Remote reception' in m.card(remote_example,home=True)
# Synthetic dates: newer dates are always preferred to older ones, even if
# older images offer a different reception type. Same-day remote batches
# cannot push out an available HRPT/LRPT/local SSTV entry.
from datetime import date
d=date(2026,12,26); old=date(2026,12,25)
r=lambda i,g,remote=False,day=d:dict(id=i,group=g,remote=remote,date=day)
rows=[r('h','HRPT'),r('l','Weather'),r('s','SSTV'),r('a','SSTV',True),r('b','SSTV',True),r('c','SSTV',True),r('old','Weather',day=old)]
assert set(x['id'] for x in m.recent_captures(rows))=={'h','l','s','a'}
assert all(x['date']==d for x in m.recent_captures(rows))
assert [x['id'] for x in m.recent_captures([r('old','HRPT',day=old),r('new','Weather')])]==['new','old']
assert '/sstv/remote/' not in h('weather/index.html')
assert '/sstv/images/' not in rem
assert f'Local captures <small>{local_count}</small>' in loc and f'Local captures <small>{local_count}</small>' in rem
assert f'Remote captures <small>{remote_count}</small>' in loc and f'Remote captures <small>{remote_count}</small>' in rem
assert 'href="/sstv/" aria-current="page">Local captures' in loc
assert 'href="/sstv/remote/" aria-current="page">Remote captures' in rem
assert 'href="/sstv/" aria-current="location"' in rem
assert '<link rel="canonical" href="https://skycatcher.space/sstv/remote/">' in rem
assert '<meta property="og:url" content="https://skycatcher.space/sstv/remote/">' in rem
assert '<meta property="og:image" content="https://skycatcher.space/sstv/remote/images/' in rem
assert 'OM4ATC · 10,489.615 MHz USB · Martin M1' in rem
assert 'https://eshail.batc.org.uk/nb/' in rem and 'Cornwall, UK' in rem
# Local titles may be curated as reception quality improves. Verify every
# local card has a unique accessible label and both distinct image links.
labels=re.findall(r'<a class="frame"[^>]+aria-label="([^"]+)"',loc)
assert len(labels)==local_count and len(set(labels))==local_count
for row in local:
    assert loc.count(f'href="{row["src"]}"') == 2
assert 'aria-label="View UmKA-1 · Partial decode,' in loc
assert 'aria-label="View UmKA-1 · Earth illustration,' in loc
assert 'aria-label="View ISS Holidays 2026 · Partial decode (image 1)' in loc
assert 'aria-label="View ISS Holidays 2026 · Partial decode (image 2)' in loc
for event in remote:
    for row in event['rows']:
        src=row['src']
        assert rem.count(f'href="{src}"') == 2
        assert f'src="{src}"' in rem
        assert (site/src.lstrip('/')).is_file()
assert rem.count('· Remote reception') >= remote_count
assert not re.search(r'\b\d{2}:\d{2}(?::\d{2})?\s*(?:UTC|MST)\b|\.(?:wav|iq)\b',rem,re.I)
m.verify(site)
print('render verified')
`;
  assert.match(execFileSync('python3', ['-B','-c',script,renderer,site], {encoding:'utf8'}), /verified/);
});
