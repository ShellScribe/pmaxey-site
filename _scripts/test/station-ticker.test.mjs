import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const renderer = fileURLToPath(new URL('../render-skycatcher.py', import.meta.url));
const site = fileURLToPath(new URL('../../', import.meta.url));

test('ticker uses actual latest published dates, does not imply partial SSTV is complete, and appears on every generated page', () => {
  const script = String.raw`
import importlib.util,pathlib,re,sys
from datetime import date
spec=importlib.util.spec_from_file_location('renderer',sys.argv[1]); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
rows=[dict(group='HRPT',title='Meteor old',date=date(2026,12,24)),dict(group='HRPT',title='Meteor M2-3',date=date(2026,12,26)),dict(group='Weather',title='Meteor M2-4',date=date(2026,12,25))]
local=[dict(title='Old image',date=date(2026,12,25)),dict(title='UmKA & friends',date=date(2026,12,26),partial=True)]
t=m.station_ticker(rows,local)
assert 'Meteor old' not in t and 'Old image' not in t
assert 'Meteor M2-3' in t and '/weather/#day-2026-12-26' in t
assert 'Meteor M2-4' in t and '/weather/#day-2026-12-25' in t
assert 'UmKA &amp; friends' in t and 'partial reception' in t and 'decoded image' not in t
assert 'times TBD' in t and 'data-expiry' in t and 'ariss.org/upcoming-sstv-events.html' in t
assert 'MSU-MR Ch 5 (10.8 µm)' in t and 'approx. 55.5°F' in t and 'not air temperature' in t
assert 'data-expiry' in m.station_ticker([],[]) and 'received imagery' not in m.station_ticker([],[])
root=pathlib.Path(sys.argv[2]); pages=m.render(root)
for name,data in pages.items():
    h=data.decode(); assert h.count('class="station-ticker"')==1, name
    assert h.index('class="station-ticker"')<h.index('<h1'),name
    assert '<button type="button" class="ticker-pause" hidden>Pause</button>' in h
print('ticker verified')
`;
  assert.match(execFileSync('python3',['-B','-c',script,renderer,site],{encoding:'utf8'}), /verified/);
});
