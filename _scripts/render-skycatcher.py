"""Render only from already-public projections. No external sources or runtime dependencies."""
import argparse
from datetime import date
from html import escape
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import struct
from zlib import crc32

SSTV_EMPTY = 'No SSTV captures have been published yet.'
WEATHER_BLURB = ('Meteor satellites send images as they pass overhead. '
                 'HRPT carries higher-resolution imagery than LRPT.')
SSTV_BLURB = ('Slow-scan television (SSTV) sends still pictures over amateur radio as audio tones. '
              'A decoder turns those tones back into an image, one line at a time.')
PNG_TYPES = {b'IHDR', b'PLTE', b'tRNS', b'IDAT', b'IEND', b'sRGB', b'gAMA', b'cHRM', b'cICP'}
SAFE_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
SITE_URL = 'https://pmaxey.com'
SOCIAL_IMAGE = '/assets/skycatcher/baja.jpg'
COLLAGE_SOCIAL_IMAGE = '/collages/images/2026-12-20-meteor-124-full-preview.jpg'
PAGE_METADATA = {
    'collages': ('/collages/', 'Satellite Image Collages | Skycatcher',
                 'Explore false-color satellite mosaics made by blending overlapping weather satellite passes.'),
    'home': ('/', 'Skycatcher | Amateur Radio Satellite Images',
             'Skycatcher is a home-grown satellite receiving station. Browse recent weather satellite images and amateur radio slow-scan television captures.'),
    'weather': ('/weather/', 'Weather Satellite Image Archive | Skycatcher',
                'Browse weather satellite images received from Meteor satellites, including 137 MHz LRPT and higher-resolution HRPT captures.'),
    'daily-capture': ('/daily-capture/', 'Daily Satellite Captures | Skycatcher',
                      'Find recent received-only Meteor LRPT images in the Skycatcher weather archive.'),
    'sstv': ('/sstv/', 'Amateur Radio SSTV Archive | Skycatcher',
             'Browse slow-scan television images received over amateur radio, with capture dates and decoding modes.'),
}



def require(ok, why):
    if not ok:
        raise ValueError(why)


def plain(root, rel):
    p = root
    for part in Path(rel).parts:
        require(part not in ('..', '/') and not (p / part).is_symlink(), 'Unsafe site path')
        p /= part
    require(p.is_file(), f'Missing site file: {rel}')
    return p


def strict_json(path, *, max_bytes=65536):
    require(path.stat().st_size <= max_bytes, 'Manifest too large')
    def pairs(items):
        out = dict(items)
        require(len(items) == len(out), 'Duplicate manifest key')
        return out
    return json.loads(path.read_text(), object_pairs_hook=pairs)


def png_size(path, max_side=4096, max_bytes=1_000_000, *, received=False):
    require(path.stat().st_size <= max_bytes, 'PNG too large')
    data = path.read_bytes()
    require(data.startswith(b'\x89PNG\r\n\x1a\n'), 'Invalid PNG')
    i, w, h, saw_data = 8, None, None, False
    while i + 12 <= len(data):
        n, tag = struct.unpack_from('>I4s', data, i)
        end = i + 12 + n
        # The received PNG exporter writes a fixed 96 DPI density chunk.
        density = received and tag == b'pHYs' and data[i+8:end-4] == bytes.fromhex('00000ec300000ec301')
        require(end <= len(data) and (tag in PNG_TYPES or density), 'Unexpected PNG metadata or structure')
        require(crc32(data[i+4:end-4]) == struct.unpack_from('>I', data, end-4)[0], 'PNG CRC mismatch')
        if i == 8:
            require(tag == b'IHDR' and n == 13, 'Missing PNG header')
            w, h = struct.unpack_from('>II', data, i+8)
            require(1 <= w <= max_side and 1 <= h <= max_side and w*h <= 8_000_000, 'Unsafe PNG dimensions')
        elif tag == b'IHDR':
            raise ValueError('Repeated PNG header')
        if tag == b'IDAT':
            saw_data = True
        if tag == b'IEND':
            require(n == 0 and saw_data and end == len(data), 'Unexpected end of PNG')
            return w, h
        i = end
    raise ValueError('Incomplete PNG')


def check_baja(path):
    require(path.stat().st_size < 1_000_000, 'Hero JPEG too large')
    data = path.read_bytes()
    require(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'), 'Invalid hero JPEG')
    i, dimensions = 2, None
    while i + 4 <= len(data):
        require(data[i] == 255, 'Invalid JPEG marker')
        tag, size = data[i+1], int.from_bytes(data[i+2:i+4], 'big')
        require(size >= 2 and i+2+size <= len(data), 'Invalid JPEG segment')
        require(tag not in range(225, 240) and tag != 254, 'Unexpected hero JPEG metadata')
        if tag in (192, 193, 194):
            require(size >= 8 and dimensions is None, 'Invalid JPEG dimensions')
            height, width = struct.unpack_from('>HH', data, i+5)
            dimensions = (width, height)
        if tag == 218:
            require(dimensions is not None, 'Missing JPEG dimensions')
            return dimensions
        i += 2+size
    raise ValueError('Missing JPEG scan')


def check_legacy_icon(root):
    # The legacy weather HTML stays byte-for-byte compatible, but browsers
    # discover the same artwork here via their conventional fallback route.
    icon = plain(root, 'favicon.ico')
    require(icon.stat().st_size <= 32768, 'Fallback icon too large')
    data = icon.read_bytes()
    require(len(data) >= 38 and struct.unpack_from('<HHH', data) == (0,1,2),
            'Expected a two-resolution fallback ICO')
    offset = 38
    for i,n in enumerate((16,32)):
        width,height,colors,reserved,planes,bpp,count,start = struct.unpack_from('<BBBBHHII',data,6+16*i)
        frame = plain(root,f'assets/skycatcher/favicon-{n}.png').read_bytes()
        require((width,height,colors,reserved,planes,bpp,count,start) ==
                (n,n,0,0,1,32,len(frame),offset)
                and data[start:start+count] == frame, 'Fallback icon differs from approved PNG')
        offset += count
    require(offset == len(data), 'Unexpected fallback icon bytes')


def capture_date(value):
    require(isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) is not None,
            'Expected ISO calendar date')
    return date.fromisoformat(value)


def sstv_rows(root):
    m = strict_json(plain(root, 'sstv/captures.json'))
    require(type(m) is dict and set(m) == {'schema','captures','hero_overlay'} and
            type(m['schema']) is int and m['schema'] == 1 and type(m['captures']) is list and
            len(m['captures']) <= 100, 'Invalid SSTV manifest')
    seen = {}
    for c in m['captures']:
        require(type(c) is dict and set(c) == {'id','title','capture_date','mode'}, 'Unexpected SSTV fields')
        identifier, title, mode = c['id'], c['title'], c['mode']
        require(isinstance(identifier, str) and len(identifier) <= 48 and SAFE_ID.fullmatch(identifier)
                and identifier not in seen, 'Invalid or duplicate SSTV ID')
        require(isinstance(title, str) and title == title.strip() and 0 < len(title) <= 90 and
                all(ch.isprintable() for ch in title), 'Invalid SSTV title')
        require(mode in ('Robot 36','Robot 72','Martin M1','Martin M2','Scottie S1','Scottie S2',
                         'PD 120','PD 180','PD 240'), 'Unsupported SSTV mode label')
        src = 'sstv/images/' + identifier + '.png'
        width, height = png_size(plain(root, src))
        seen[identifier] = dict(id=identifier, title=title, date=capture_date(c['capture_date']),
                                mode=mode, group='SSTV', src='/' + src, width=width, height=height)
    images = root / 'sstv/images'
    if images.exists() or images.is_symlink():
        require(not images.is_symlink() and images.is_dir() and
                {p.name for p in images.iterdir()} == {i+'.png' for i in seen}, 'Unlisted SSTV image')
    overlay = m['hero_overlay']
    require(overlay is None or isinstance(overlay, str) and overlay in seen, 'Unknown SSTV hero image')
    return list(seen.values()), seen.get(overlay)


def weather_rows(root):
    m = strict_json(plain(root, 'daily-capture/passes.json'))
    require(type(m) is dict and set(m) == {'schema','passes'} and type(m['schema']) is int and
            m['schema'] == 2 and isinstance(m['passes'], list) and len(m['passes']) <= 7,
            'Invalid public weather manifest')
    out = []
    for c in m['passes']:
        require(type(c) is dict and set(c) == {'satellite','capture_date','pass_summary','coverage','image'},
                'Unexpected public weather fields')
        day = capture_date(c['capture_date'])
        title = c['satellite']
        require(title in ('Meteor M2-3','Meteor M2-4'), 'Invalid weather label')
        im = c['image']
        require(type(im) is dict and set(im) == {'src','width','height'}, 'Invalid weather image')
        src = im['src']
        require(isinstance(src, str) and bool(re.fullmatch(
                    re.escape(f'images/{day}-{title[7:].lower()}-') + r'[0-9a-f]{24}\.png', src)),
                'Unexpected weather image path')
        width, height = png_size(plain(root, 'daily-capture/' + src), max_side=8192)
        require(type(im['width']) is int and type(im['height']) is int and
                (width,height) == (im['width'],im['height']), 'Weather image size mismatch')
        out.append(dict(id=src, title=title, date=day, mode='137 MHz LRPT', group='Weather',
                        src='/daily-capture/' + src, width=width, height=height))
    require([c['date'] for c in out] == sorted({c['date'] for c in out}, reverse=True),
            'Weather capture dates must be unique and newest first')
    return out


def hrpt_rows(root):
    """Manually approved weather images, separate from the automatic feed."""
    manifest = strict_json(plain(root, 'weather/hrpt.json'))
    require(type(manifest) is dict and set(manifest) == {'schema', 'captures'} and
            type(manifest['schema']) is int and manifest['schema'] == 1 and
            type(manifest['captures']) is list and len(manifest['captures']) <= 100,
            'Invalid HRPT manifest')
    out = {}
    for c in manifest['captures']:
        require(type(c) is dict and set(c)-{'product'} == {'id', 'satellite', 'capture_date', 'width', 'height'},
                'Unexpected public HRPT fields')
        identifier, title = c['id'], c['satellite']
        require(type(identifier) is str and len(identifier) <= 64 and
                SAFE_ID.fullmatch(identifier) and identifier not in out,
                'Invalid or duplicate HRPT ID')
        require(title in ('Meteor M2-3', 'Meteor M2-4'), 'Invalid HRPT label')
        day = capture_date(c['capture_date'])
        src = 'weather/hrpt/' + identifier + '.jpg'
        image = plain(root, src)
        dimensions = check_baja(image)
        width, height = c['width'], c['height']
        require(type(width) is int and type(height) is int and
                1 <= width <= 4096 and 1 <= height <= 4096 and
                width * height <= 8_000_000 and dimensions == (width, height),
                'HRPT image size mismatch')
        product = c.get('product')
        require(product in (None, 'AVHRR 124 false color', 'AVHRR 124 false color · uncorrected', 'AVHRR 3B45 IR false color',
                            'AVHRR 124 false color · approximate coastlines', 'AVHRR 3B45 IR false color · approximate coastlines'),
                'Invalid HRPT product label')
        if product == 'AVHRR 124 false color · uncorrected':
            product = 'AVHRR 124 false color'
        out[identifier] = dict(id=identifier, title=title, date=day, mode='L-band · HRPT' + (' · ' + product if product else ''),
                               group='HRPT', src='/' + src, width=width, height=height, product=product)
    images = root / 'weather/hrpt'
    if images.exists() or images.is_symlink():
        require(not images.is_symlink() and images.is_dir() and
                {p.name for p in images.iterdir()} == {i + '.jpg' for i in out},
                'Unlisted HRPT image')
    return list(out.values())


RECEIVED_PRODUCTS = {
    'MSU-MR 124 false color', 'AVHRR 124 false color', 'AVHRR 3a21 false color',
    'AVHRR 221 false color', 'MSU-MR visible grayscale', 'AVHRR 3B45 IR false color',
    'AVHRR 543B IR false color', '10.8 µm longwave IR', '12 µm longwave IR', '3.9 µm shortwave IR',
}


def curated_lrpt_rows(root):
    """Explicitly approved received-only LRPT images."""
    manifest_path = root / 'weather/lrpt.json'
    directory = root / 'weather/lrpt'
    if not manifest_path.exists() and not manifest_path.is_symlink():
        require(not directory.exists() and not directory.is_symlink(), 'Unlisted curated LRPT images')
        return []
    manifest = strict_json(plain(root, 'weather/lrpt.json'), max_bytes=262144)
    require(type(manifest) is dict and set(manifest) == {'schema', 'captures'} and
            type(manifest['schema']) is int and manifest['schema'] == 1 and
            type(manifest['captures']) is list and len(manifest['captures']) <= 500,
            'Invalid curated LRPT manifest')
    out = {}
    for c in manifest['captures']:
        require(type(c) is dict and set(c) == {'id','satellite','capture_date','product','width','height'},
                'Unexpected curated LRPT fields')
        title, identifier = c['satellite'], c['id']
        require(title in ('Meteor M2-3','Meteor M2-4'), 'Invalid LRPT satellite')
        day = capture_date(c['capture_date'])
        expected = f"{day}-meteor-{title[7:].lower()}-124-cropped"
        require(isinstance(identifier, str) and identifier not in out, 'Invalid curated LRPT ID')
        product = c['product']
        if identifier == expected:
            require(product == 'MSU-MR 124 false color · cropped', 'Invalid legacy LRPT product')
        else:
            prefix = f"{day}-meteor-{title[7:].lower()}-rx-"
            require(re.fullmatch(re.escape(prefix) + r'[a-f0-9]{20}', identifier) and
                    product in RECEIVED_PRODUCTS, 'Invalid received LRPT archive record')
        src = 'weather/lrpt/' + identifier + '.png'
        received = identifier != expected
        width,height = png_size(plain(root, src), max_side=1500 if received else 4096,
                                max_bytes=8_000_000, received=received)
        require(type(c['width']) is int and type(c['height']) is int and
                (width,height) == (c['width'],c['height']), 'Curated LRPT dimensions mismatch')
        out[identifier] = dict(id=identifier, title=title, date=day,
                               mode='137 MHz LRPT · ' + product, group='Weather',
                               src='/' + src, width=width, height=height)
    require(not directory.is_symlink() and directory.is_dir() and
            {p.name for p in directory.iterdir()} == {i + '.png' for i in out},
            'Unlisted curated LRPT image')
    return list(out.values())


def sorted_captures(rows):
    # The public feeds intentionally do not give exact capture times. For ties, put
    # manually curated captures first within a day, then break ties by stable ID.
    return sorted(rows, key=lambda c: (-c['date'].toordinal(), {'HRPT': 0, 'SSTV': 1, 'Weather': 2}[c['group']], c['id']))


def capture_mode(c, *, home=False):
    # Descriptive variants are already present in the approved HRPT file IDs.
    # The public LRPT mode and capture classification remain untouched.
    mode = c['mode']
    if home and c['group'] == 'HRPT':
        mode = mode.replace(' · HRPT', '', 1)
    if c['group'] == 'HRPT' and not c.get('product'):
        variants = (
            ('morning-221', 'AVHRR 221'),
            ('morning-543b-ir', '543B IR'),
            ('afternoon-221', 'AVHRR 221'),
            ('afternoon-3a21', '3A21'),
            ('evening-ir', 'IR'),
            ('high-pass-ir', 'IR · high pass'),
            ('-baja', 'Baja'),
        )
        for fragment, label in variants:
            if fragment in c['id']:
                mode += ' · ' + label
                break
    return mode


def card(c, *, home=False):
    title, src = (escape(c[k], quote=True) for k in ('title','src'))
    mode = escape(capture_mode(c, home=home), quote=True)
    stamp = c['date'].strftime('%b %d, %Y').replace(' 0', ' ')
    tag = {'SSTV': 'Amateur · SSTV', 'HRPT': 'Weather · HRPT', 'Weather': 'Weather · LRPT'}[c['group']]
    tag_markup = f'<span class="capture-tag">{tag}</span>' if home else ''
    if c['group'] == 'SSTV':
        alt = f'{title}, received as a slow-scan television image'
    elif c['id'] == '2026-12-18-meteor-m2-3-baja':
        alt = 'False-color satellite image of Baja California and the Gulf of California'
    elif c['group'] == 'HRPT':
        alt = f'High-resolution weather satellite image from {title}'
    else:
        alt = f'Weather satellite image from {title} received via LRPT'
    detail = escape(capture_mode(c), quote=True)
    image_link = 'Open image' if c['group'] == 'Weather' and '-rx-' in c['id'] else 'Full resolution'
    # Direct link still opens the image when JS fails or is disabled.
    return (f'<article class="card"><a class="frame" href="{src}" aria-label="View {title}, {stamp} · {detail}">'
            f'<img width="{c["width"]}" height="{c["height"]}" src="{src}" alt="{alt}" loading="lazy"></a>'
            f'<div class="caption">{tag_markup}<strong>{title}</strong>'
            f'<div class="meta">{mode}</div>'
            f'<a class="full-resolution" href="{src}" aria-label="{image_link}: {title}, {stamp}, {detail}">'
            f'{image_link}</a></div></article>')


def cards(rows, *, home=False):
    # A date heading represents precisely the captures in that group. Sort
    # order and the four-entry homepage limit are applied by the caller.
    heading = 'h3' if home else 'h2'
    groups = []
    for day, entries in groupby(rows, key=lambda row: row['date']):
        stamp = day.strftime('%b %d, %Y').replace(' 0', ' ')
        groups.append(f'<section class="capture-day" aria-labelledby="day-{day}">'
                      f'<{heading} class="date-heading" id="day-{day}"><time datetime="{day}">'
                      f'{stamp}</time></{heading}><div class="gallery-grid">\n'
                      + '\n'.join(card(row, home=home) for row in entries) + '\n</div></section>')
    return '\n'.join(groups)


def hero(overlay):
    layer = (f'<img class="collage-sstv" src="{escape(overlay["src"],quote=True)}" alt="">'
             if overlay else '')
    show_overlay = " has-sstv" if overlay else ""
    return (f'<section class="intro" aria-labelledby="station"><div class="collage{show_overlay}">'
            '<img class="collage-img" src="/assets/skycatcher/baja.jpg" alt="" width="1440" height="987">'
            + layer + '<div class="collage-copy"><h1 id="station">Skycatcher</h1>'
            '<p>A home-grown satellite receiving station</p></div></div></section>')


def page(name, content, fixture, has_collages=False, *, assets):
    route, title, description = PAGE_METADATA[name]
    url = SITE_URL + route
    metadata = f'<meta name="description" content="{escape(description, quote=True)}">'
    if not fixture:
        metadata += f'<link rel="canonical" href="{url}">'
        for key, value in (
            ('og:type', 'website'), ('og:site_name', 'Skycatcher'),
            ('og:title', title), ('og:description', description), ('og:url', url),
            ('og:image', SITE_URL + (COLLAGE_SOCIAL_IMAGE if name == 'collages' else SOCIAL_IMAGE)),
            ('og:image:alt', 'False-color mosaic from two Meteor passes' if name == 'collages' else 'Weather satellite capture of Baja California'),
        ):
            metadata += f'<meta property="{key}" content="{escape(value, quote=True)}">'
        metadata += '<meta name="twitter:card" content="summary_large_image">'
    links = [('home', '/', 'Home', None), ('weather', '/weather/', 'Weather archive', 'Weather'),
             ('sstv', '/sstv/', 'SSTV archive', 'SSTV')]
    if has_collages:
        links.append(('collages', '/collages/', 'Collages', None))
    nav_links = []
    for slug, href, label, short in links:
        accessible = f'aria-label="{label}" ' if short else ''
        active = ' aria-current="page"' if name == slug else ''
        text = (f'<span class="nav-full">{label}</span><span class="nav-short" aria-hidden="true">{short}</span>'
                if short else label)
        nav_links.append(f'<a {accessible}href="{href}"{active}>{text}</a>')
    nav = ''.join(nav_links)
    robots = '<meta name="robots" content="noindex,nofollow">' if fixture else ''
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">{robots}'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="color-scheme" content="dark">'
            f'<title>{escape(title)}</title>{metadata}'
            f'<link rel="stylesheet" href="{assets["gallery.css"]}">' 
            '<link rel="icon" type="image/png" sizes="16x16" href="/assets/skycatcher/favicon-16.png">'
            '<link rel="icon" type="image/png" sizes="32x32" href="/assets/skycatcher/favicon-32.png">'
            f'<script defer src="{assets["gallery.js"]}"></script></head><body class="site {name}">' 
            '<header><div class="wrap"><strong><a href="/" aria-label="Paul Maxey, Skycatcher home">Paul Maxey</a></strong>'
            f'<nav aria-label="Site navigation">{nav}</nav></div></header><main class="wrap">{content}'
            '<footer>Powered by Skycatcher API</footer></main>'
            '<dialog id="capture-viewer" aria-label="Full capture"><figure><img alt=""><figcaption></figcaption></figure>'
            '<form method="dialog"><button>Close</button></form></dialog></body></html>\n').encode()


def collage_content(root, singles):
    manifest = root / 'collages/captures.json'
    if not manifest.exists():
        return None
    data = strict_json(plain(root, 'collages/captures.json'))
    require(set(data) == {'schema', 'collages'} and data['schema'] == 1
            and isinstance(data['collages'], list) and data['collages'], 'Invalid collage catalog')
    sections = []
    ids = set()
    singles = {row['id']: row for row in singles}
    for row in data['collages']:
        require(set(row) in ({'id', 'date', 'title', 'detail', 'views', 'sources'},
                             {'id', 'date', 'title', 'detail', 'views', 'sources', 'recipe'}), 'Invalid collage entry')
        ident = row['id']
        require(isinstance(ident, str) and SAFE_ID.fullmatch(ident) and ident not in ids, 'Invalid collage ID')
        ids.add(ident)
        day = capture_date(row['date'])
        require(all(isinstance(row[k], str) and 0 < len(row[k]) < 250 for k in ('title', 'detail')),
                'Invalid collage description')
        recipe = row.get('recipe', 'AVHRR 124 false color')
        require(recipe in ('AVHRR 124 false color', 'AVHRR 3B45 IR false color',
                           'MSU-MR 124 false color',
                           'MSU-MR 124 false color + 3.9 µm shortwave IR',
                           'AVHRR 3a21 false color + 3.9 µm shortwave IR'), 'Invalid collage recipe')
        kinds = [view.get('kind') for view in row['views']]
        require(kinds in (['full', 'us'], ['full']), 'Invalid collage views')
        images = []
        for v in row['views']:
            require(set(v) == {'kind', 'label', 'alt', 'width', 'height'}, 'Invalid collage view')
            require(all(type(v[n]) is int and 0 < v[n] <= 4096 for n in ('width','height')), 'Invalid collage size')
            require(all(isinstance(v[n],str) and 0 < len(v[n]) < 250 for n in ('label','alt')), 'Invalid collage label')
            base = f'collages/images/{ident}-{v["kind"]}'
            full = plain(root, base + '.webp')
            thumb = plain(root, base + '-preview.jpg')
            require(0 < full.stat().st_size < 24_000_000 and 0 < thumb.stat().st_size < 2_000_000,
                    'Collage file exceeds its size limit')
            label, alt = escape(v['label'],quote=True), escape(v['alt'],quote=True)
            images.append(f'<figure class="mosaic-view"><a class="frame" href="/{base}.webp" aria-label="View {alt}">'
                          f'<img src="/{base}-preview.jpg" width="{v["width"]}" height="{v["height"]}" alt="{alt}" loading="lazy"></a>'
                          f'<figcaption class="caption">{label} · <a href="/{base}.webp">Full resolution</a></figcaption></figure>')
        require(isinstance(row['sources'], list) and
                (2 <= len(row['sources']) <= 12 or (kinds == ['full'] and not row['sources'])) and
                all(isinstance(i,str) and i in singles for i in row['sources']) and
                len(set(row['sources'])) == len(row['sources']), 'Invalid collage sources')
        sources = [singles[i] for i in row['sources']]
        def source_label(source):
            title = source['title']
            peers = [s for s in sources if s['title'] == title]
            if len(peers) == 1:
                return title
            day = source['date'].strftime('%b %d').replace(' 0', ' ')
            same_day = [s for s in peers if s['date'] == source['date']]
            if len(same_day) > 1:
                return f"{title} ({day}, {capture_mode(source).split(' · ')[-1]})"
            return f"{title} ({day})"
        links = ' · '.join(f'<a href="{escape(source["src"],quote=True)}">{escape(source_label(source))}</a>'
                           for source in sources)
        source_links = '<p class="meta">Individual passes: ' + links + '</p>' if links else ''
        sections.append((day, f'<article class="mosaic" id="{ident}"><h2>{escape(row["title"])}</h2>'
                         f'<p class="meta"><time datetime="{day.isoformat()}">{day.strftime("%b %d, %Y")}</time>'
                         f' · {escape(recipe)}</p><p class="archive-blurb">{escape(row["detail"])}</p>'
                         + ''.join(images) + source_links + '</article>'))
    return ('<section class="archive-page">'
            '<h1>Collages</h1><p class="archive-blurb">Satellite captures and pass segments combined into maps. '
            'Dark areas indicate missing coverage.</p>'
            + ''.join(html for _,html in sorted(sections, reverse=True)) + '</section>')


def render(root, *, fixture=False):
    check_baja(plain(root, 'assets/skycatcher/baja.jpg'))
    for n in (16,32):
        require(png_size(plain(root,f'assets/skycatcher/favicon-{n}.png')) == (n,n),
                'Unexpected favicon dimensions')
    check_legacy_icon(root)
    # Content-derived versions keep HTML and assets in sync across browser/CDN caches.
    assets = {}
    for asset in ('gallery.css','gallery.js'):
        rel = f'assets/skycatcher/{asset}'
        digest = sha256(plain(root, rel).read_bytes()).hexdigest()[:12]
        assets[asset] = f'/{rel}?v={digest}'
    singles = hrpt_rows(root)
    daily = weather_rows(root)
    curated = curated_lrpt_rows(root)
    weather = daily + curated + singles
    weather_blurb = WEATHER_BLURB
    if any(row['mode'].endswith('3.9 µm shortwave IR') for row in curated):
        weather_blurb += ' Shortwave IR images show qualitative contrast.'
    sstv, overlay = sstv_rows(root)
    recent = hero(overlay) + '<section class="latest" aria-labelledby="latest"><h2 id="latest">Recent images</h2>'
    recent += cards(sorted_captures(sstv + weather)[:4], home=True) + '</section>'
    def archive(title, blurb, rows, empty=''):
        return (f'<section class="archive-page">'
                f'<h1>{title}</h1><p class="archive-blurb">{blurb}</p>'
                + (cards(sorted_captures(rows)) if rows else f'<p>{empty}</p>') + '</section>')
    collages = collage_content(root, singles + curated)
    pages = {
        'index.html': page('home', recent, fixture, collages is not None, assets=assets),
        'weather/index.html': page('weather', archive('Weather archive', weather_blurb, weather), fixture, collages is not None, assets=assets),
        'sstv/index.html': page('sstv', archive('SSTV archive', SSTV_BLURB, sstv, SSTV_EMPTY), fixture, collages is not None, assets=assets),
    }
    if not daily:
        require(curated, 'An empty daily feed requires a curated LRPT archive')
        images = root / 'daily-capture/images'
        require(not images.is_symlink() and (not images.exists() or
                images.is_dir() and not any(images.iterdir())), 'Unlisted legacy daily images')
        recent_dates = list(dict.fromkeys(row['date'] for row in sorted_captures(curated)))[:7]
        links = ''.join(f'<li><a href="/weather/#day-{day}"><time datetime="{day}">'
                        f'{day.strftime("%b %d, %Y").replace(" 0", " ")}</time></a></li>'
                        for day in recent_dates)
        content = ('<section class="archive-page"><h1>Daily captures</h1>'
                   '<p class="archive-blurb">Find recent received-only Meteor LRPT images '
                   'in the <a href="/weather/">Weather archive</a>.</p>'
                   f'<ul>{links}</ul></section>')
        pages['daily-capture/index.html'] = page('daily-capture', content, fixture,
                                                 collages is not None, assets=assets)
    if collages is not None:
        pages['collages/index.html'] = page('collages', collages, fixture, True, assets=assets)
    return pages


def verify(root, *, fixture=False):
    for rel, html in render(root, fixture=fixture).items():
        require(plain(root, rel).read_bytes() == html, f'Stale or unexpected generated HTML: {rel}')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    flags = p.add_mutually_exclusive_group(required=True)
    flags.add_argument('--write', action='store_true')
    flags.add_argument('--check', action='store_true')
    p.add_argument('--fixture-noindex', action='store_true')
    args = p.parse_args()
    if args.check:
        verify(args.root, fixture=args.fixture_noindex)
    else:
        for rel, data in render(args.root, fixture=args.fixture_noindex).items():
            path = args.root / rel
            require(not path.is_symlink() and not path.parent.is_symlink(), 'Unsafe generated file')
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)


if __name__ == '__main__':
    main()
