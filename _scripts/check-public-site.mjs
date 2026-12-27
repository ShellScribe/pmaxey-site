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
const canonicalPages = {
  'index.html': 'https://pmaxey.com/',
  'weather/index.html': 'https://pmaxey.com/weather/',
  'sstv/index.html': 'https://pmaxey.com/sstv/',
  'sstv/remote/index.html': 'https://pmaxey.com/sstv/remote/',
  'collages/index.html': 'https://pmaxey.com/collages/',
  'aos/index.html': 'https://pmaxey.com/aos/',
};
const sitemap = await readFile(join(root, 'sitemap.xml'), 'utf8');
assert.match(sitemap, /<urlset xmlns="http:\/\/www\.sitemaps\.org\/schemas\/sitemap\/0\.9">/);
assert.deepEqual([...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(m => m[1]), Object.values(canonicalPages));
assert.match(await readFile(join(root, 'robots.txt'), 'utf8'), /^Sitemap: https:\/\/pmaxey\.com\/sitemap\.xml$/m);
const titles = new Set();
const descriptions = new Set();
for (const [entry, url] of Object.entries(canonicalPages)) {
  const html = await readFile(join(root, entry), 'utf8');
  assert.deepEqual([...html.matchAll(/<link rel="canonical" href="([^"]+)">/g)].map(m => m[1]), [url]);
  assert.ok(html.includes(`<meta property="og:url" content="${url}">`));
  const remoteFile = entry === 'sstv/remote/index.html';
  const remoteManifest = remoteFile ? JSON.parse(await readFile(join(root, 'sstv/remote/captures.json'), 'utf8')) : null;
  const remoteEvents = remoteManifest?.events.slice().sort((a,b) => b.capture_date.localeCompare(a.capture_date) || a.id.localeCompare(b.id));
  const social = remoteEvents?.length ? '/sstv/remote/images/' + remoteEvents[0].captures[0].id + '.png' : entry === 'collages/index.html'
    ? '/collages/images/2026-12-20-meteor-124-full-preview.jpg'
    : '/assets/skycatcher/baja.jpg';
  assert.ok(html.includes('<meta property="og:image" content="https://pmaxey.com' + social + '">'));
  assert.match(html, /href="\/collages\/"(?: aria-current="page")?>Collages<\/a>/);
  assert.match(html, /href="\/aos\/"(?: aria-current="page")?>AOS<\/a>/);
  assert.doesNotMatch(html, /<meta name="robots"[^>]*noindex/);
  titles.add(html.match(/<title>([^<]+)<\/title>/)?.[1]);
  descriptions.add(html.match(/<meta name="description" content="([^"]+)">/)?.[1]);
  for (const tag of html.matchAll(/<img [^>]*loading="lazy">/g)) {
    if (/class="coastline-layer(?: layer-awaiting)?"/.test(tag[0])) {
      assert.match(tag[0], /alt="" aria-hidden="true"/, 'Coastline layers are decorative, not separate images');
      assert.match(tag[0], /src="\/assets\/skycatcher\/coastlines\/[a-f0-9]{32}\.png\?v=[a-f0-9]{12}"/);
    } else {
      assert.match(tag[0], /alt="[^"]+"/, 'Capture thumbnails need meaningful alt text');
    }
  }
}
assert.ok(!titles.has(undefined) && titles.size === Object.keys(canonicalPages).length);
assert.ok(!descriptions.has(undefined) && descriptions.size === Object.keys(canonicalPages).length);

const manifest = JSON.parse(await readFile(join(root, 'daily-capture/passes.json'), 'utf8'));
assert.deepEqual(Object.keys(manifest).sort(), ["passes", "schema"]);
assert.equal(manifest.schema, 2);
assert.ok(Array.isArray(manifest.passes) && manifest.passes.length <= 7);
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
const daily = await readFile(join(root, 'daily-capture/index.html'), 'utf8');
assert.doesNotMatch(daily, /\b\d{2}:\d{2}(?::\d{2})?\s*(?:UTC|MST)\b|\b(?:rise|set|peak)_utc\b|Calculated pass times and azimuths/i);
const dailyArchive = daily.replace(/<aside class="station-ticker"[\s\S]*?<\/aside>/, "");
const dailyDates = [...dailyArchive.matchAll(/<time[^>]* datetime="([^"]+)"/g)].map(m => m[1]);
if (manifest.passes.length) {
  const recent = manifest.passes.slice(0, 4);
  assert.deepEqual(dailyDates, recent.map(pass => pass.capture_date));
  assert.deepEqual([...daily.matchAll(/<img[^>]* src="([^"]+)"/g)].map(m => m[1]),
    recent.map(pass => pass.image.src), 'Use only existing public captures');
  assert.deepEqual([...daily.matchAll(/<a[^>]* href="([^"]+)"/g)].map(m => m[1]),
    recent.slice(1).map(pass => pass.image.src), 'Open the matching archived images');
  assert.match(daily, /<script src="\.\.\/assets\/skycatcher-gallery\.js" defer><\/script>/);
  assert.doesNotMatch(daily, /https?:\/\/|data:image|pandastor\.com/i);
} else {
  const curated = JSON.parse(await readFile(join(root, 'weather/lrpt.json'), 'utf8'));
  const dates = [...new Set(curated.captures.map(capture => capture.capture_date))].sort().reverse().slice(0, 7);
  assert.ok(dates.length);
  assert.deepEqual(dailyDates, dates);
  assert.doesNotMatch(daily, /<img[^>]* src="/);
  const weather = await readFile(join(root, 'weather/index.html'), 'utf8');
  for (const day of dates) {
    assert.ok(daily.includes(`href="/weather/#day-${day}"`) && weather.includes(`id="day-${day}"`));
  }
}
assert.ok((await stat(join(root, 'assets/skycatcher-gallery.js'))).isFile());
execFileSync('python3', ['-B', fileURLToPath(new URL('./render-skycatcher.py', import.meta.url)),
  root, '--check'], { stdio: 'inherit' });
const notFound = await readFile(join(root, '404.html'), 'utf8');
assert.match(notFound, /name="robots" content="noindex"/);
assert.doesNotMatch(notFound, /data-contact-url|href="\/(about|experience|projects|skills|contact)(?:\/|")/);
console.info('Capture, retired routes, and public asset checks passed (' + checked + ' text assets).');
