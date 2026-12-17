import assert from 'node:assert/strict';
import { readFile, readdir, stat } from 'node:fs/promises';
import { resolve, join, extname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';

const root = resolve(process.argv[2] || '_site');
let checked = 0;
async function scan(dir) {
  for (const entry of await readdir(dir)) {
    const path = join(dir, entry);
    if ((await stat(path)).isDirectory()) { await scan(path); continue; }
    if (!['.html', '.js', '.json', '.xml', '.txt', '.css', '.yml', '.toml', '.mjs', '.map'].includes(extname(path))) continue;
    const text = await readFile(path, 'utf8');
    // The existing terminal prompt is a username@hostname, not a contact address.
    const emails = text.match(/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/g) || [];
    assert.deepEqual(emails.filter(e => e !== 'guest@pmaxey.com'), [], 'Contact address in ' + path);
    assert.ok(!/TURNSTILE_SECRET|CONTACT_EMAIL|XXXX\.DUMMY\.TOKEN|1x0000000000000000000000000000000AA|pandastor\.com|\b(?:rise|set|peak)_utc\b/i.test(text), 'Private/test implementation in ' + path);
    checked++;
  }
}
await scan(root);
for (const name of ['_worker', '_scripts', '_dev', 'docs', '.dev.vars', 'package.json']) {
  await assert.rejects(stat(join(root, name)), { code: 'ENOENT' });
}
const retired = ['about', 'experience', 'projects', 'skills', 'contact', 'work', 'me'];
for (const page of retired) {
  await assert.rejects(stat(join(root, page)), { code: 'ENOENT' });
  await assert.rejects(stat(join(root, page + '.html')), { code: 'ENOENT' });
}
await assert.rejects(stat(join(root, 'sitemap.xml')), { code: 'ENOENT' });
assert.doesNotMatch(await readFile(join(root, 'robots.txt'), 'utf8'), /^sitemap:/im);

const manifest = JSON.parse(await readFile(join(root, 'daily-capture/passes.json'), 'utf8'));
assert.deepEqual(Object.keys(manifest).sort(), ["passes", "schema"]);
assert.equal(manifest.schema, 2);
assert.ok(manifest.passes.length > 0);
for (const pass of manifest.passes) {
  assert.deepEqual(Object.keys(pass).sort(), ['capture_date', 'coverage', 'image', 'pass_summary', 'satellite']);
  assert.match(pass.capture_date, /^\d{4}-\d{2}-\d{2}$/);
  assert.match(pass.satellite, /^Meteor M2-[34]$/);
  assert.ok(['full', 'partial'].includes(pass.coverage));
  assert.deepEqual(Object.keys(pass.image).sort(), ['height', 'src', 'width']);
  // Image-only captures deliberately omit unverified pass geometry.
  if (pass.pass_summary !== null) {
    assert.deepEqual(Object.keys(pass.pass_summary).sort(), ['peak_elevation_band_deg', 'sector']);
    assert.ok(['east', 'west'].includes(pass.pass_summary.sector));
    const band = pass.pass_summary.peak_elevation_band_deg;
    assert.ok(Array.isArray(band) && band.length === 2 && Number.isInteger(band[0]) &&
      band[0] >= 0 && band[0] <= 80 && band[0] % 10 === 0 &&
      band[1] === band[0] + (band[0] === 80 ? 10 : 9));
  }
  assert.match(pass.image.src, /^images\/[a-z0-9-]+\.png$/);
  assert.ok((await stat(join(root, 'daily-capture', pass.image.src))).isFile());
}
const recent = manifest.passes.slice(0, 4);
for (const entry of ['daily-capture/index.html']) {
  const html = await readFile(join(root, entry), 'utf8');
  const nested = entry.startsWith('daily-capture/');
  const prefix = nested ? '' : 'daily-capture/';
  assert.doesNotMatch(html, /\b\d{2}:\d{2}(?::\d{2})?\s*(?:UTC|MST)\b|\b(?:rise|set|peak)_utc\b|Calculated pass times and azimuths/i);
  assert.deepEqual([...html.matchAll(/<time[^>]* datetime="([^"]+)"/g)].map(m => m[1]),
    recent.map(pass => pass.capture_date), 'Only dates from the public archive may appear');
  assert.deepEqual([...html.matchAll(/<img[^>]* src="([^"]+)"/g)].map(m => m[1]),
    recent.map(pass => prefix + pass.image.src), 'Use only existing public captures');
  assert.deepEqual([...html.matchAll(/<a[^>]* href="([^"]+)"/g)].map(m => m[1]),
    recent.slice(1).map(pass => prefix + pass.image.src), 'Open the matching archived images');
  assert.deepEqual([...html.matchAll(/<script src="([^"]+)" defer><\/script>/g)].map(m => m[1]),
    [(nested ? '../' : '') + 'assets/skycatcher-gallery.js']);
  assert.doesNotMatch(html, /https?:\/\/|data:image|pandastor\.com/i, 'No remote or private asset references');
}
assert.ok((await stat(join(root, 'assets/skycatcher-gallery.js'))).isFile());
execFileSync('python3', ['-B', fileURLToPath(new URL('./render-skycatcher.py', import.meta.url)),
  root, '--check'], { stdio: 'inherit' });
const notFound = await readFile(join(root, '404.html'), 'utf8');
assert.match(notFound, /name="robots" content="noindex"/);
assert.doesNotMatch(notFound, /data-contact-url|href="\/(about|experience|projects|skills|contact)(?:\/|")/);
console.info('Capture, retired routes, and public asset checks passed (' + checked + ' text assets).');
