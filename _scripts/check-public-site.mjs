import assert from 'node:assert/strict';
import { readFile, readdir, stat } from 'node:fs/promises';
import { resolve, join, extname } from 'node:path';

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
    assert.ok(!/TURNSTILE_SECRET|CONTACT_EMAIL|XXXX\.DUMMY\.TOKEN|1x0000000000000000000000000000000AA/.test(text), 'Private/test implementation in ' + path);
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
assert.equal(manifest.schema, 1);
assert.ok(manifest.passes.length > 0);
for (const pass of manifest.passes) {
  assert.match(pass.image.src, /^images\/[a-z0-9-]+\.png$/);
  assert.ok((await stat(join(root, 'daily-capture', pass.image.src))).isFile());
}
for (const entry of ['index.html', 'daily-capture/index.html']) {
  const html = await readFile(join(root, entry), 'utf8');
  assert.ok(html.includes(manifest.passes[0].image.src), 'Current capture missing from ' + entry);
}
const notFound = await readFile(join(root, '404.html'), 'utf8');
assert.match(notFound, /name="robots" content="noindex"/);
assert.doesNotMatch(notFound, /data-contact-url|href="\/(about|experience|projects|skills|contact)(?:\/|")/);
console.info('Capture, retired routes, and public asset checks passed (' + checked + ' text assets).');
