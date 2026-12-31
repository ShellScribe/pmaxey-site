import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

test('ticker takes newly published local captures and attributes SNR by exact capture ID', () => {
  const renderer = fileURLToPath(new URL('../render-skycatcher.py', import.meta.url));
  const script = `
from datetime import date
from runpy import run_path
from sys import argv

entries = run_path(argv[1])['latest_station_entries']
day = date(2026, 12, 27)
older = dict(id='earlier', title='Meteor M2-3', date=day)
newer = dict(id='newer', title='Meteor M2-3', date=day)
sstv = dict(id='umka', title='UmKA-1 SSTV', date=date(2026, 12, 26), partial=True)
lrpt = dict(id='lrpt', title='Meteor M2-4', date=day)
assert entries([older], [], [], {'earlier': 4.9}) == [
    'DEC 27 · M2-3 HRPT · Avg SNR 4.9 dB',
]
assert entries([newer, older], [lrpt], [sstv], {'earlier': 4.9}) == [
    'DEC 27 · M2-3 HRPT received',
    'DEC 26 · UmKA-1 SSTV partial decode',
]
assert entries([], [], [dict(sstv, title='ISS Holidays 2026 · Partial decode')], {}) == [
    'DEC 26 · ISS Holidays 2026 · Partial decode',
]
assert entries([newer], [dict(lrpt, date=date(2026, 12, 28))], [], {}) == [
    'DEC 28 · M2-4 LRPT received',
]
assert entries([newer, older], [], [], {'newer': 8.13}) == [
    'DEC 27 · M2-3 HRPT · Avg SNR 8.1 dB',
]
print('verified')
`;
  assert.match(execFileSync('python3', ['-B', '-c', script, renderer], { encoding: 'utf8' }), /verified/);
});
