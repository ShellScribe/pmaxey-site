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
    assert len(events) == 1 and len(events[0]['rows']) == 4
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
    assert len(m.remote_sstv_events(root)[0]['rows']) == 4
print('remote manifest verified')
`;
  assert.match(execFileSync('python3', ['-B','-c',script,renderer,site], {encoding:'utf8'}), /verified/);
});

test('generated remote archive has distinct source navigation, canonical and direct image paths; local and home stay separate', () => {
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
assert '/sstv/remote/images/' not in loc and '/sstv/remote/' not in home
assert '/sstv/remote/' not in h('weather/index.html')
assert '/sstv/images/' not in rem
assert f'Local captures <small>{local_count}</small>' in loc and f'Local captures <small>{local_count}</small>' in rem
assert f'Remote captures <small>{remote_count}</small>' in loc and f'Remote captures <small>{remote_count}</small>' in rem
assert 'href="/sstv/" aria-current="page">Local captures' in loc
assert 'href="/sstv/remote/" aria-current="page">Remote captures' in rem
assert 'href="/sstv/" aria-current="location"' in rem
assert '<link rel="canonical" href="https://pmaxey.com/sstv/remote/">' in rem
assert '<meta property="og:url" content="https://pmaxey.com/sstv/remote/">' in rem
assert '<meta property="og:image" content="https://pmaxey.com/sstv/remote/images/' in rem
assert 'OM4ATC · 10,489.615 MHz USB · Martin M1' in rem
assert 'https://eshail.batc.org.uk/nb/' in rem and 'Cornwall, UK' in rem
assert 'aria-label="View UmKA-1 SSTV (image 1)' in loc
assert 'aria-label="View UmKA-1 SSTV (image 2)' in loc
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
