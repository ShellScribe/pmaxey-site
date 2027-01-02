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
from zlib import crc32, decompressobj, error as zlib_error

SSTV_EMPTY = 'No SSTV captures have been published yet.'
REMOTE_SSTV_EMPTY = 'No remote SSTV captures have been published yet.'
SSTV_MODES = ('Robot 36','Robot 72','Martin M1','Martin M2','Scottie S1','Scottie S2',
              'PD 120','PD 180','PD 240')
REMOTE_RECEIVERS = {'goonhilly-websdr': ('Goonhilly WebSDR', 'Cornwall, UK', 'https://eshail.batc.org.uk/nb/')}
REMOTE_SSTV_BLURB = ('Images decoded from recorded radio audio received at remote stations. '
                     'These are separate from captures made with my own antennas in Tucson.')
WEATHER_BLURB = ('Meteor satellites send images as they pass overhead. '
                 'HRPT carries higher-resolution imagery than LRPT.')
SSTV_BLURB = ('Slow-scan television (SSTV) sends still pictures over amateur radio as audio tones. '
              'These images were received with my own antennas in Tucson.')
PNG_TYPES = {b'IHDR', b'PLTE', b'tRNS', b'IDAT', b'IEND', b'sRGB', b'gAMA', b'cHRM', b'cICP'}
SAFE_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
SITE_URL = 'https://skycatcher.space'
SOCIAL_IMAGE = '/assets/skycatcher/baja.jpg'
COLLAGE_SOCIAL_IMAGE = '/collages/images/2026-12-20-meteor-124-full-preview.jpg'
PAGE_METADATA = {
    'aos': ('/aos/', 'Acquisition of Signal | Skycatcher',
            'How Skycatcher receives satellite imagery through its home-built antennas, radios, and decoders.'),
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
    'sstv-remote': ('/sstv/remote/', 'Remote SSTV Archive | Skycatcher',
                    'Browse amateur radio slow-scan television images decoded from audio received by remote radio stations.'),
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


def png_size(path, max_side=4096, max_bytes=1_000_000, *, received=False, max_pixels=8_000_000):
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
            require(1 <= w <= max_side and 1 <= h <= max_side and w*h <= max_pixels, 'Unsafe PNG dimensions')
        elif tag == b'IHDR':
            raise ValueError('Repeated PNG header')
        if tag == b'IDAT':
            saw_data = True
        if tag == b'IEND':
            require(n == 0 and saw_data and end == len(data), 'Unexpected end of PNG')
            return w, h
        i = end
    raise ValueError('Incomplete PNG')


def usable_rgba_alpha(path, dims):
    """Bounded PNG inflation; validate every scanline and reconstruct alpha only."""
    data = path.read_bytes()
    require(data[24:26] == b'\x08\x06' and data[26:29] == b'\0\0\0',
            'Expected noninterlaced 8-bit RGBA coastline layer')
    i, chunks = 8, []
    while i + 12 <= len(data):
        n, tag = struct.unpack_from('>I4s', data, i)
        if tag == b'IDAT': chunks.append(data[i+8:i+8+n])
        i += n+12
    w,h=dims; stride=4*w+1; expected=stride*h; dec=decompressobj()
    try:
        raw=dec.decompress(b''.join(chunks),expected+1)
    except zlib_error as exc:
        raise ValueError('Invalid coastline PNG compression') from exc
    require(len(raw)==expected and dec.eof and not dec.unused_data and not dec.unconsumed_tail,
            'Invalid coastline PNG scanlines')
    require(all(v<=4 for v in raw[::stride]), 'Invalid coastline PNG filter')
    prior=bytearray(w); zero=nonzero=False
    for offset in range(0,expected,stride):
        filt=raw[offset]; row=bytearray(raw[offset+4:offset+stride:4])
        if filt:
            for x in range(w):
                a=row[x-1] if x else 0; b=prior[x]; c=prior[x-1] if x else 0
                if filt==1: pred=a
                elif filt==2: pred=b
                elif filt==3: pred=(a+b)//2
                else:
                    p=a+b-c; pa,pb,pc=abs(p-a),abs(p-b),abs(p-c)
                    pred=a if pa<=pb and pa<=pc else b if pb<=pc else c
                row[x]=(row[x]+pred)&255
        zero |= 0 in row
        nonzero |= any(row)
        if zero and nonzero:return
        prior=row
    raise ValueError('Coastline layer must be transparent and nonempty')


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
        require(type(c) is dict and set(c) in (
            {'id','title','capture_date','mode'}, {'id','title','capture_date','mode','partial'}),
            'Unexpected SSTV fields')
        require('partial' not in c or c['partial'] is True, 'Invalid SSTV partial-reception flag')
        identifier, title, mode = c['id'], c['title'], c['mode']
        require(isinstance(identifier, str) and len(identifier) <= 48 and SAFE_ID.fullmatch(identifier)
                and identifier not in seen, 'Invalid or duplicate SSTV ID')
        require(isinstance(title, str) and title == title.strip() and 0 < len(title) <= 90 and
                all(ch.isprintable() for ch in title), 'Invalid SSTV title')
        require(mode in SSTV_MODES, 'Unsupported SSTV mode label')
        src = 'sstv/images/' + identifier + '.png'
        width, height = png_size(plain(root, src))
        seen[identifier] = dict(id=identifier, title=title, date=capture_date(c['capture_date']),
                                mode=mode, group='SSTV', src='/' + src, width=width, height=height,
                                partial=c.get('partial', False))
    images = root / 'sstv/images'
    if images.exists() or images.is_symlink():
        require(not images.is_symlink() and images.is_dir() and
                {p.name for p in images.iterdir()} == {i+'.png' for i in seen}, 'Unlisted SSTV image')
    overlay = m['hero_overlay']
    require(overlay is None or isinstance(overlay, str) and overlay in seen, 'Unknown SSTV hero image')
    return list(seen.values()), seen.get(overlay)



def remote_sstv_events(root, local_ids=()):
    """Remote captures retain separate provenance and may appear on the homepage."""
    m = strict_json(plain(root, 'sstv/remote/captures.json'))
    require(type(m) is dict and set(m) == {'schema', 'events'} and
            type(m['schema']) is int and m['schema'] == 1 and type(m['events']) is list and
            len(m['events']) <= 100, 'Invalid remote SSTV manifest')
    event_ids, capture_ids, events = set(), set(local_ids), []
    image_names = set()
    digests = set()

    def identifier(value, seen):
        require(isinstance(value, str) and len(value) <= 48 and SAFE_ID.fullmatch(value) and
                value not in seen, 'Invalid or duplicate remote SSTV ID')
        seen.add(value)
        return value

    def text(value, maximum):
        require(isinstance(value, str) and value == value.strip() and 0 < len(value) <= maximum and
                all(ch.isprintable() for ch in value), 'Invalid remote SSTV text')
        return value

    for e in m['events']:
        require(type(e) is dict and set(e) == {'id', 'capture_date', 'satellite', 'event', 'transmitter',
                'frequency_hz', 'sideband', 'mode', 'receiver', 'captures'}, 'Unexpected remote SSTV fields')
        event_id = identifier(e['id'], event_ids)
        day = capture_date(e['capture_date'])
        satellite, event = text(e['satellite'], 32), text(e['event'], 90)
        transmitter = e['transmitter']
        require(isinstance(transmitter, str) and re.fullmatch(r'[A-Z0-9]{3,12}(?:/[A-Z0-9]{1,6})?', transmitter),
                'Invalid remote SSTV transmitter')
        require(type(e['frequency_hz']) is int and 1_000_000 <= e['frequency_hz'] <= 300_000_000_000 and
                e['frequency_hz'] % 1000 == 0, 'Invalid nominal remote SSTV frequency')
        require(e['sideband'] in ('USB', 'LSB', 'FM') and e['mode'] in SSTV_MODES,
                'Unsupported remote SSTV mode')
        require(isinstance(e['receiver'], str) and e['receiver'] in REMOTE_RECEIVERS,
                'Unknown remote SSTV receiver')
        require(type(e['captures']) is list and 1 <= len(e['captures']) <= 100 and
                len(image_names) + len(e['captures']) <= 1000, 'Invalid remote SSTV captures')
        rows = []
        for c in e['captures']:
            require(type(c) is dict and set(c) == {'id', 'title'}, 'Unexpected remote SSTV capture fields')
            row_id = identifier(c['id'], capture_ids)
            title = text(c['title'], 90)
            src = f'sstv/remote/images/{row_id}.png'
            path = plain(root, src)
            width, height = png_size(path)
            digest = sha256(path.read_bytes()).digest()
            require(digest not in digests, 'Duplicate remote SSTV image')
            digests.add(digest)
            image_names.add(path.name)
            rows.append(dict(id=row_id, title=title, date=day, mode=e['mode'], group='SSTV',
                             src='/' + src, width=width, height=height, remote=True, satellite=satellite))
        events.append(dict(id=event_id, date=day, satellite=satellite, event=event, transmitter=transmitter,
                           frequency_hz=e['frequency_hz'], sideband=e['sideband'], mode=e['mode'],
                           receiver=REMOTE_RECEIVERS[e['receiver']], rows=rows))
    images = root / 'sstv/remote/images'
    require(not images.is_symlink() and (images.is_dir() or not image_names) and
            (not images.exists() or {p.name for p in images.iterdir()} == image_names),
            'Unlisted remote SSTV image')
    return sorted(events, key=lambda e: (-e['date'].toordinal(), e['id']))


def sstv_archive_nav(local_count, remote_count, *, remote=False):
    links = (('/sstv/', 'Local captures', local_count, not remote),
             ('/sstv/remote/', 'Remote captures', remote_count, remote))
    return ('<div class="reception-nav" role="navigation" aria-label="SSTV reception source">' +
            ''.join(f'<a href="{href}"' + (' aria-current="page"' if active else '') +
                    f'>{label} <small>{count}</small></a>' for href, label, count, active in links) + '</div>')


def remote_sstv_content(events, local_count):
    nav = sstv_archive_nav(local_count, sum(len(e['rows']) for e in events), remote=True)
    groups = []
    for day, day_events in groupby(events, key=lambda e: e['date']):
        stamp = day.strftime('%b %d, %Y').replace(' 0', ' ')
        parts = []
        for e in day_events:
            name, location, url = (escape(v, quote=True) for v in e['receiver'])
            label = escape(e['satellite'] + ' · ' + e['event'])
            metadata = escape(f"{e['transmitter']} · {e['frequency_hz']/1_000_000:,.3f} MHz {e['sideband']} · {e['mode']}")
            count = len(e['rows'])
            count_label = 'One complete image' if count == 1 else f'{count} complete images'
            # Four complete images in this approved event; numbers elsewhere are derived, never inferred.
            if count == 4:
                count_label = 'Four complete images'
            parts.append(f'<section class="remote-event" aria-labelledby="event-{e["id"]}">'
                         f'<div class="remote-info"><h3 id="event-{e["id"]}">{label}</h3>'
                         f'<div class="meta">{metadata}</div><p>Remote receiver: '
                         f'<a href="{url}">{name}</a>, {location}. {count_label} decoded from recorded audio.</p></div>'
                         '<div class="gallery-grid">\n' +
                         '\n'.join(card(row) for row in e['rows']) + '\n</div></section>')
        groups.append(f'<section class="capture-day" aria-labelledby="day-{day}">'
                      f'<h2 class="date-heading" id="day-{day}"><time datetime="{day}">{stamp}</time></h2>' +
                      ''.join(parts) + '</section>')
    return '<section class="archive-page"><h1>SSTV archive</h1>' + nav +            f'<p class="archive-blurb">{REMOTE_SSTV_BLURB}</p>' +            (''.join(groups) or f'<p>{REMOTE_SSTV_EMPTY}</p>') + '</section>'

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


COAST_CATALOG = 'assets/skycatcher/coastlines.json'
COAST_DIRECTORY = 'assets/skycatcher/coastlines'
SHA256_HEX = re.compile(r'[a-f0-9]{64}')


def encoded_dimensions(path):
    """Bounded dimensions from the actual JPEG, PNG or WebP header."""
    size = path.stat().st_size
    require(0 < size < 24_000_000, 'Invalid coastline base size')
    data = path.read_bytes()
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        require(data[12:16] == b'IHDR', 'Missing PNG header')
        return struct.unpack_from('>II', data, 16)
    if data.startswith(b'\xff\xd8'):
        i = 2
        while i + 4 <= len(data):
            require(data[i] == 255, 'Invalid coastline base JPEG marker')
            tag = data[i+1]
            n = int.from_bytes(data[i+2:i+4], 'big')
            require(n >= 2 and i+2+n <= len(data), 'Invalid JPEG segment')
            if tag in (192, 193, 194):
                require(n >= 8, 'Invalid JPEG dimensions')
                h, w = struct.unpack_from('>HH', data, i+5)
                return w, h
            require(tag != 218, 'Missing JPEG size')
            i += 2+n
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        require(int.from_bytes(data[4:8], 'little') + 8 == len(data), 'Invalid WebP size')
        kind = data[12:16]
        chunk = data[20:30]
        if kind == b'VP8X' and len(chunk) >= 10:
            return int.from_bytes(chunk[4:7], 'little')+1, int.from_bytes(chunk[7:10], 'little')+1
        if kind == b'VP8L' and len(chunk) >= 5 and chunk[0] == 47:
            bits = int.from_bytes(chunk[1:5], 'little')
            return (bits & 0x3fff)+1, ((bits >> 14) & 0x3fff)+1
        if kind == b'VP8 ' and len(chunk) >= 10 and chunk[3:6] == b'\x9d\x01\x2a':
            w, h = struct.unpack_from('<HH', chunk, 6)
            return w & 0x3fff, h & 0x3fff
    raise ValueError('Unsupported coastline base image format')


def coastline_catalog(root):
    """Optional public sidecar. No private coordinates, capture timestamps, or source provenance."""
    path = root / COAST_CATALOG
    folder = root / COAST_DIRECTORY
    if not path.exists() and not path.is_symlink():
        require(not folder.exists() and not folder.is_symlink(), 'Unlisted coastline layers')
        return {}
    data = strict_json(plain(root, COAST_CATALOG), max_bytes=262144)
    require(type(data) is dict and set(data) in ({'schema','layers'},{'schema','layers','unavailable'})
            and type(data['schema']) is int and data['schema'] == 1
            and type(data['layers']) is list and len(data['layers']) <= 1000, 'Invalid coastline catalog')
    rows, names = {}, set()
    for row in data['layers']:
        require(type(row) is dict and set(row) == {'base','layer','width','height','base_sha256','layer_sha256','quality'},
                'Invalid coastline fields')
        base, layer = row['base'], row['layer']
        require(isinstance(base,str) and re.fullmatch(
                r'(?:weather/(?:hrpt|lrpt)/[a-z0-9-]+\.(?:jpg|png)|daily-capture/images/[a-z0-9-]+\.png|collages/images/[a-z0-9-]+\.(?:jpg|webp))', base)
                and base not in rows, 'Invalid or duplicate coastline base')
        require(isinstance(layer,str) and re.fullmatch(re.escape(COAST_DIRECTORY) + r'/[a-f0-9]{32}\.png',layer)
                and layer not in names, 'Invalid or duplicate coastline layer')
        require(row['quality'] in ('approximate','approximate-stale','direct'), 'Invalid coastline quality')
        require(all(type(row[name]) is int and 1 <= row[name] <= 4096 for name in ('width','height'))
                and row['width']*row['height'] <= 16_777_216, 'Invalid coastline dimensions')
        for name in ('base_sha256','layer_sha256'):
            require(type(row[name]) is str and SHA256_HEX.fullmatch(row[name]), 'Invalid coastline digest')
        base_obj, layer_obj = plain(root,base), plain(root,layer)
        require(sha256(base_obj.read_bytes()).hexdigest()==row['base_sha256'], 'Coastline base digest mismatch')
        require(sha256(layer_obj.read_bytes()).hexdigest()==row['layer_sha256'], 'Coastline layer digest mismatch')
        dims = row['width'],row['height']
        require(encoded_dimensions(base_obj)==dims and png_size(layer_obj,max_side=4096,max_bytes=4_000_000,max_pixels=16_777_216)==dims,
                'Coastline layer dimension mismatch')
        # Only native 8-bit RGBA PNG, no opaque indexed/RGB substitute.
        usable_rgba_alpha(layer_obj,dims)
        rows[base] = row
        names.add(layer)
    require(not folder.is_symlink() and (folder.is_dir() or not names), 'Missing coastline directory')
    if folder.exists():
        require({str(p.relative_to(root)) for p in folder.iterdir()}==names, 'Unlisted coastline layer')
    return rows


def unavailable_coastlines(root, layers):
    path = root / COAST_CATALOG
    if not path.exists():
        return {}
    data = strict_json(plain(root, COAST_CATALOG), max_bytes=262144)
    items = data.get('unavailable', [])
    require(type(items) is list and len(items) <= 1000, 'Invalid unavailable coastline catalog')
    notes = {}
    for item in items:
        require(type(item) is dict and set(item) == {'base','reason'}, 'Unexpected unavailable coastline fields')
        base, reason = item['base'], item['reason']
        require(type(base) is str and base not in layers and base not in notes, 'Invalid/duplicate unavailable coastline base')
        require(reason in ('unavailable','no-coastline','fixed-original'), 'Invalid coastline unavailable reason')
        notes[base] = reason
    return notes


COASTLINE_NOTES = {'unavailable':'Coastline layer unavailable',
                   'no-coastline':'No coastline found in mapped swath'}


def versioned_base(src,row):
    # Bind display to the exact clean base and layer generation; stable bare URLs remain usable.
    return src + ('?v=' + row['base_sha256'][:12] if row else '')


def layer_url(row):
    return '/' + row['layer'] + '?v=' + row['layer_sha256'][:12]


def coastline_image(row):
    if not row:
        return ''
    # Decorative vector layer is distinct from the meaningful received-image alt.
    return (f'<img class="coastline-layer layer-awaiting" src="{layer_url(row)}" width="{row["width"]}" '
            f'height="{row["height"]}" alt="" aria-hidden="true" loading="lazy">')


def coastline_data(row, note=None):
    if not row:
        return f' data-coast-note="{note}"' if note else ''
    return (f' data-full-coast="{layer_url(row)}" data-coast-quality="{row["quality"]}" data-coast-key="{row["base"]}"')


def coastline_label(row, note=None):
    if not row:
        return f'<span class="coastline-note">{COASTLINE_NOTES[note]}</span>' if note in COASTLINE_NOTES else ''
    label = {'approximate':'Approximate coastlines','approximate-stale':'Approximate coastlines','direct':'Coastlines'}[row['quality']]
    return f'<span class="coastline-note">{label}</span>'


def coastline_toggle(row=None, *, modal=False, title=''):
    if not row and not modal:
        return ''
    key = f' data-coast-key="{escape(row["base"], quote=True)}"' if row else ''
    name = escape(f'Coastlines for {title}' if title else 'Coastlines for this image', quote=True)
    return (f'<button type="button" class="coastline-toggle" aria-label="{name}" aria-pressed="true" '
            f'hidden data-coast-toggle{key}>Coastlines on</button>')


# Skycatcher M3 received HRPT
def hrpt_rows(root):
    """Manually approved weather images, separate from the automatic feed."""
    manifest = strict_json(plain(root, 'weather/hrpt.json'), max_bytes=262144)
    require(type(manifest) is dict and set(manifest) == {'schema', 'captures'} and
            type(manifest['schema']) is int and manifest['schema'] == 1 and
            type(manifest['captures']) is list and len(manifest['captures']) <= 500,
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
        stem = 'weather/hrpt/' + identifier
        src = stem + ('.png' if (root / (stem + '.png')).exists() else '.jpg')
        image = plain(root, src)
        dimensions = (png_size(image, max_bytes=8_000_000, received=True)
                      if src.endswith('.png') else check_baja(image))
        width, height = c['width'], c['height']
        require(type(width) is int and type(height) is int and
                1 <= width <= 4096 and 1 <= height <= 4096 and
                width * height <= 8_000_000 and dimensions == (width, height),
                'HRPT image size mismatch')
        product = c.get('product')
        require(product in RECEIVED_PRODUCTS or product in (None, 'AVHRR 124 false color', 'AVHRR 124 false color · uncorrected', 'AVHRR 3B45 IR false color',
                            'AVHRR 124 false color · approximate coastlines', 'AVHRR 3B45 IR false color · approximate coastlines'),
                'Invalid HRPT product label')
        if product == 'AVHRR 124 false color · uncorrected':
            product = 'AVHRR 124 false color'
        out[identifier] = dict(id=identifier, title=title, date=day, mode='L-band · HRPT' + (' · ' + product if product else ''),
                               group='HRPT', src='/' + src, width=width, height=height, product=product)
    images = root / 'weather/hrpt'
    if images.exists() or images.is_symlink():
        require(not images.is_symlink() and images.is_dir() and
                {p.name for p in images.iterdir()} == {Path(row['src']).name for row in out.values()},
                'Unlisted HRPT image')
    return list(out.values())


RECEIVED_PRODUCTS = {
    'Desert Orbit v2 false color',
    'Moonlight HRPT IR false color',
    'Desert Orbit v2 false color · approximate boundaries',
    'Desert Orbit LRPT false color',
    'Desert Orbit LRPT false color · stale orbital data, approximate boundaries',
    'Moonlight LRPT IR · approximate boundaries',
    'Moonlight LRPT IR · stale orbital data, approximate boundaries',
    'MSU-MR 124 false color · stale orbital data, approximate boundaries',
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
        width,height = png_size(plain(root, src), max_side=1568 if received else 4096,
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


def recent_captures(rows, limit=4):
    # Public records expose dates, not precise times. Within each date, show
    # one image per reception type before filling remaining spaces with the
    # stable gallery order. A new remote event must not hide all local images.
    recent = []
    for _, entries in groupby(sorted_captures(rows), key=lambda row: row['date']):
        first, rest, seen = [], [], set()
        for row in entries:
            group = (row['group'], bool(row.get('remote')))
            (rest if group in seen else first).append(row)
            seen.add(group)
        recent.extend(first + rest)
        if len(recent) >= limit:
            break
    return recent[:limit]


def capture_mode(c, *, home=False):
    # Descriptive variants are already present in the approved HRPT file IDs.
    # The public LRPT mode and capture classification remain untouched.
    mode = c['mode']
    if c['group'] == 'SSTV' and c.get('partial'):
        mode += ' · Partial reception'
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


def card(c, *, home=False, distinct=''):
    title, src = (escape(c[k], quote=True) for k in ('title','src'))
    mode = escape(capture_mode(c, home=home), quote=True)
    remote = c.get('remote', False)
    if remote:
        if home:
            mode = escape(c['satellite'], quote=True) + ' · ' + mode
        mode += ' · Remote reception'
    stamp = c['date'].strftime('%b %d, %Y').replace(' 0', ' ')
    tag = {'SSTV': 'Amateur · SSTV', 'HRPT': 'Weather · HRPT', 'Weather': 'Weather · LRPT'}[c['group']]
    tag_markup = f'<span class="capture-tag">{tag}</span>' if home else ''
    if c['group'] == 'SSTV':
        alt = f'{title}, received as a slow-scan television image'
        if remote:
            alt = f'{title}, decoded from remote slow-scan television reception'
    elif c['id'] == '2026-12-18-meteor-m2-3-baja':
        alt = 'False-color satellite image of Baja California and the Gulf of California'
    elif c['group'] == 'HRPT':
        alt = f'High-resolution weather satellite image from {title}'
    else:
        alt = f'Weather satellite image from {title} received via LRPT'
    detail = escape(capture_mode(c), quote=True)
    if home and remote:
        detail = escape(c['satellite'], quote=True) + ' · ' + detail + ' · Remote reception'
    image_link = 'Open image' if c['group'] == 'Weather' and '-rx-' in c['id'] else 'Full resolution'
    accessible_title = title
    if c['group'] == 'SSTV' and not home:
        image_link = 'Open original'
        accessible_title += distinct
        detail += ' · Remote reception' if remote else ' · Local reception'
        if remote:
            accessible_title += ', ' + escape(c['satellite'], quote=True)
    # Direct link still opens the image when JS fails or is disabled.
    layer = c.get('coastline')
    note = c.get('coastline_note')
    src = versioned_base(src, layer)
    return (f'<article class="card"><a class="frame" href="{src}" aria-label="View {accessible_title}, {stamp} · {detail}"{coastline_data(layer,note)}>'
            f'<img width="{c["width"]}" height="{c["height"]}" src="{src}" alt="{alt}" loading="lazy">{coastline_image(layer)}</a>'
            f'<div class="caption">{tag_markup}<strong>{title}</strong>'
            f'<div class="meta">{mode}</div>{coastline_label(layer,note)}'
            f'<div class="capture-actions">{coastline_toggle(layer, title=c["title"] + ", " + str(c["date"]))}'
            f'<a class="full-resolution" href="{src}" aria-label="{image_link}: {accessible_title}, {stamp}, {detail}">'
            f'{image_link}</a></div></div></article>')


def cards(rows, *, home=False):
    # A date heading represents precisely the captures in that group. Sort
    # order and the four-entry homepage limit are applied by the caller.
    heading = 'h3' if home else 'h2'
    groups = []
    for day, entries in groupby(rows, key=lambda row: row['date']):
        entries = list(entries)
        counts = {}
        for row in entries:
            key = (row['title'], row['mode'], row.get('partial'))
            counts[key] = counts.get(key, 0) + 1
        seq = {}
        def distinct(row):
            key = (row['title'], row['mode'], row.get('partial'))
            seq[key] = seq.get(key, 0) + 1
            return f' (image {seq[key]})' if counts[key] > 1 else ''
        stamp = day.strftime('%b %d, %Y').replace(' 0', ' ')
        groups.append(f'<section class="capture-day" aria-labelledby="day-{day}">'
                      f'<{heading} class="date-heading" id="day-{day}"><time datetime="{day}">'
                      f'{stamp}</time></{heading}><div class="gallery-grid">\n'
                      + '\n'.join(card(row, home=home, distinct=distinct(row) if not home and row['group'] == 'SSTV' else '') for row in entries) + '\n</div></section>')
    return '\n'.join(groups)


def hero(overlay):
    layer = (f'<img class="collage-sstv" src="{escape(overlay["src"],quote=True)}" alt="">'
             if overlay else '')
    show_overlay = " has-sstv" if overlay else ""
    return (f'<section class="intro" aria-labelledby="station"><div class="collage{show_overlay}">'
            '<img class="collage-img" src="/assets/skycatcher/baja.jpg" alt="" width="1440" height="987">'
            + layer + '<div class="collage-copy"><h1 id="station">Skycatcher</h1>'
            '<p>A home-grown satellite receiving station</p></div></div></section>')


def latest_station_entries(hrpt, lrpt, sstv, measured):
    captures = []
    weather = [('HRPT', row) for row in hrpt] + [('LRPT', row) for row in lrpt]
    if weather:
        # Publishers prepend new records. Use the gallery's HRPT priority for date ties.
        captures.append(max(weather, key=lambda capture: capture[1]['date']))
    if sstv:
        captures.append(('SSTV', max(sstv, key=lambda row: row['date'])))
    entries = []
    for mode, row in sorted(captures, key=lambda capture: capture[1]['date'], reverse=True):
        day = row['date'].strftime('%b %d').upper()
        if mode == 'SSTV':
            copy = row['title']
            if row.get('partial'):
                if not copy.lower().endswith('partial decode'):
                    copy += ' partial decode'
            else:
                copy += ' received'
        else:
            copy = f"{row['title'].removeprefix('Meteor ')} {mode} received"
        if row['id'] in measured:
            if mode != 'SSTV':
                copy = copy.removesuffix(' received')
            copy += f" · Avg SNR {measured[row['id']]:.1f} dB"
        entries.append(f'{day} · {copy}')
    return entries


def station_ticker(root, assets, hrpt, lrpt, sstv):
    config = root / 'assets/skycatcher/station-ticker.json'
    if not config.exists():
        return ''
    data = strict_json(plain(root, 'assets/skycatcher/station-ticker.json'))
    require(isinstance(data, dict) and set(data) == {'avg_snr_db'}, 'Invalid station ticker data')
    measured = data['avg_snr_db']
    require(isinstance(measured, dict) and
            all(SAFE_ID.fullmatch(key) and type(value) in (int, float) and -100 <= value <= 100
                for key, value in measured.items()), 'Invalid station ticker measurements')
    entries = latest_station_entries(hrpt, lrpt, sstv, measured)
    if not entries:
        return ''
    for asset in ('station-ticker.css', 'station-ticker.js'):
        rel = f'assets/skycatcher/{asset}'
        digest = sha256(plain(root, rel).read_bytes()).hexdigest()[:12]
        assets[asset] = f'/{rel}?v={digest}'
    messages = ' <span class="station-ticker-divider" aria-hidden="true">•</span> '.join(
        f'<span class="station-ticker-entry">{escape(entry)}</span>' for entry in entries
    )
    return ('<aside class="station-ticker" aria-label="Ticker">'
            '<div class="station-ticker-content" id="station-ticker-content">'
            f'<p class="station-ticker-message">{messages}</p>'
            '<div class="station-ticker-belt" aria-hidden="true"><div class="station-ticker-track"></div></div></div>'
            '<button class="station-ticker-control" type="button" aria-controls="station-ticker-content" '
            'aria-label="Pause scrolling ticker" aria-pressed="false" hidden></button></aside>')


def page(name, content, fixture, has_collages=False, *, assets, remote_social=None, ticker=''):
    route, title, description = PAGE_METADATA[name]
    url = SITE_URL + route
    metadata = f'<meta name="description" content="{escape(description, quote=True)}">'
    if not fixture:
        metadata += f'<link rel="canonical" href="{url}">'
        for key, value in (
            ('og:type', 'website'), ('og:site_name', 'Skycatcher'),
            ('og:title', title), ('og:description', description), ('og:url', url),
            ('og:image', SITE_URL + (remote_social['src'] if remote_social else COLLAGE_SOCIAL_IMAGE if name == 'collages' else SOCIAL_IMAGE)),
            ('og:image:alt', remote_social['title'] + ' (remote SSTV reception)' if remote_social else 'False-color mosaic from two Meteor passes' if name == 'collages' else 'Weather satellite capture of Baja California'),
        ):
            metadata += f'<meta property="{key}" content="{escape(value, quote=True)}">'
        metadata += '<meta name="twitter:card" content="summary_large_image">'
    links = [('home', '/', 'Home', None), ('weather', '/weather/', 'Weather archive', 'Weather'),
             ('sstv', '/sstv/', 'SSTV archive', 'SSTV')]
    if has_collages:
        links.append(('collages', '/collages/', 'Collages', None))
    links.append(('aos', '/aos/', 'AOS', None))
    nav_links = []
    for slug, href, label, short in links:
        accessible = f'aria-label="{label}" ' if short else ''
        active = ' aria-current="page"' if name == slug else ' aria-current="location"' if name == 'sstv-remote' and slug == 'sstv' else ''
        text = (f'<span class="nav-full">{label}</span><span class="nav-short" aria-hidden="true">{short}</span>'
                if short else label)
        nav_links.append(f'<a {accessible}href="{href}"{active}>{text}</a>')
    nav = ''.join(nav_links)
    robots = '<meta name="robots" content="noindex,nofollow">' if fixture else ''
    viewer_status = '<p class="viewer-status" role="status" hidden></p>' if name in ('sstv','sstv-remote') else ''
    body_class = 'sstv sstv-remote' if name == 'sstv-remote' else name
    masthead = '<strong><a href="/" aria-label="Skycatcher home">Skycatcher</a></strong>'
    ticker_assets = ''
    if ticker:
        body_class += ' with-station-ticker'
        masthead = ''
        ticker_assets = (f'<link rel="stylesheet" href="{assets["station-ticker.css"]}">'
                         f'<script defer src="{assets["station-ticker.js"]}"></script>')
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">{robots}'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="color-scheme" content="dark">'
            f'<title>{escape(title)}</title>{metadata}'
            f'<link rel="stylesheet" href="{assets["gallery.css"]}">' 
            '<link rel="icon" type="image/png" sizes="16x16" href="/assets/skycatcher/favicon-16.png">'
            '<link rel="icon" type="image/png" sizes="32x32" href="/assets/skycatcher/favicon-32.png">'
            f'<script defer src="{assets["gallery.js"]}"></script>{ticker_assets}</head>'
            f'<body class="site {body_class}">{ticker}<header><div class="wrap">{masthead}'
            f'<nav aria-label="Site navigation">{nav}</nav></div></header><main class="wrap">{content}'
            '<footer>Powered by Skycatcher API</footer></main>'
            '<dialog id="capture-viewer" aria-label="Full capture"><figure><div class="viewer-frame"><img class="viewer-base" alt="">'
            '<img class="viewer-coastline coastline-layer" alt="" aria-hidden="true" hidden></div><figcaption></figcaption></figure>' + viewer_status
            + '<div class="capture-actions viewer-actions">' + coastline_toggle(modal=True) + '<form method="dialog"><button>Close</button></form></div></dialog></body></html>\n').encode()


def collage_content(root, singles, coastlines, used, notes, notes_used):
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
            thumb_layer, full_layer = coastlines.get(base+'-preview.jpg'), coastlines.get(base+'.webp')
            thumb_note,full_note=notes.get(base+'-preview.jpg'),notes.get(base+'.webp')
            for candidate in (base+'-preview.jpg',base+'.webp'):
                if candidate in notes:notes_used.add(candidate)
            for layer in (thumb_layer,full_layer):
                if layer:
                    used.add(layer['base'])
            full_src = versioned_base('/'+base+'.webp',full_layer)
            thumb_src = versioned_base('/'+base+'-preview.jpg',thumb_layer)
            images.append(f'<figure class="mosaic-view"><a class="frame" href="{full_src}" aria-label="View {alt}"{coastline_data(full_layer,full_note)}>'
                          f'<img src="{thumb_src}" width="{v["width"]}" height="{v["height"]}" alt="{alt}" loading="lazy">{coastline_image(thumb_layer)}</a>'
                          f'<figcaption class="caption">{label}{coastline_label(thumb_layer or full_layer,thumb_note or full_note)}<div class="capture-actions">{coastline_toggle(full_layer or thumb_layer, title=v["label"]) if thumb_layer else ""}<a href="{full_src}">Full resolution</a></div></figcaption></figure>')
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


def aos_content(root):
    """The fixed receive-only station schematic and verified public examples."""
    for asset in ['assets/skycatcher/aos/skycatcher-137.jpg', 'assets/skycatcher/aos/lrpt-example.jpg', 'assets/skycatcher/aos/skycatcher-l-band-flared-in-use.jpg', 'assets/skycatcher/aos/hrpt-example.jpg', 'assets/skycatcher/aos/skycatcher-mini.jpg', 'assets/skycatcher/aos/sstv-example.jpg']:
        require(0 < plain(root, asset).stat().st_size < 300_000, "Invalid AOS thumbnail")
    for capture in ['weather/lrpt/2026-12-21-meteor-m2-4-124-cropped.png', 'weather/hrpt/2026-12-20-meteor-m2-4-124-uncorrected.jpg', 'sstv/images/anniversary.png']:
        plain(root, capture)
    return """<h1>AOS</h1><p class="archive-blurb">Acquisition of signal. How Skycatcher receives images from orbit.</p>
<section class="station" aria-label="Skycatcher signal paths"><h2 class="station-title">Skycatcher ground station</h2>
<div class="column-labels" aria-hidden="true"><span>SPACECRAFT</span><span>ANTENNA</span><span>RECEPTION / DECODE</span><span>RECEIVED IMAGE</span></div><article class="channel" aria-label="LRPT weather downlink">
<div class="source"><svg viewBox="0 0 80 44" aria-hidden="true"><g stroke="currentColor" fill="none" stroke-width="1.4" transform="rotate(-12 40 22)"><path d="M33 10h14v24H33zM3 14h27v16H3zM50 14h27v16H50zM30 22h3M47 22h3M40 10V4M40 34v7M12 14v16M21 14v16M3 22h27M59 14v16M68 14v16M50 22h27"/></g></svg><h3>Meteor-M2-3 / M2-4</h3><p>LRPT weather downlink</p></div>
<div class="antenna"><figure><img class="photo" src="/assets/skycatcher/aos/skycatcher-137.jpg" alt="Skycatcher-137, actual station antenna"><figcaption><span class="freq">137 MHz</span><h3>Skycatcher-137</h3><p>QFH · 137.1–137.9 MHz</p></figcaption></figure></div>
<div class="receiver"><strong>Nooelec SAWbird+ NOAA</strong><p>137 MHz LNA / filter</p><strong>Generic RTL2832U OEM</strong><p>RTL-SDR receiver</p><strong>SatDump</strong><p>LRPT decoding</p></div>
<div class="product"><a href="/weather/lrpt/2026-12-21-meteor-m2-4-124-cropped.png"><figure><img class="photo" src="/assets/skycatcher/aos/lrpt-example.jpg" alt="Actual received image: Meteor-M2-4"><figcaption><strong>Meteor-M2-4</strong><p>LRPT · 21 Dec 2026</p></figcaption></figure></a></div>
</article><article class="channel" aria-label="HRPT weather downlink">
<div class="source"><svg viewBox="0 0 80 44" aria-hidden="true"><g stroke="currentColor" fill="none" stroke-width="1.4" transform="rotate(-12 40 22)"><path d="M33 10h14v24H33zM3 14h27v16H3zM50 14h27v16H50zM30 22h3M47 22h3M40 10V4M40 34v7M12 14v16M21 14v16M3 22h27M59 14v16M68 14v16M50 22h27"/></g></svg><h3>Meteor-M2-3 / M2-4</h3><p>HRPT weather downlink</p></div>
<div class="antenna"><figure><img class="photo" src="/assets/skycatcher/aos/skycatcher-l-band-flared-in-use.jpg" alt="Rear view of the L-band helix and homemade flared reflector on a tripod during reception"><figcaption><span class="freq">1.7 GHz</span><h3>L-band helix</h3><p>Homemade flared reflector · 1700 MHz</p></figcaption></figure></div>
<div class="receiver"><strong>Nooelec SAWbird+ GOES</strong><p>L-band LNA / filter</p><strong>Nooelec NESDR SMArt XTR v5</strong><p>SDR receiver</p><strong>SatDump</strong><p>HRPT decoding</p></div>
<div class="product"><a href="/weather/hrpt/2026-12-20-meteor-m2-4-124-uncorrected.jpg"><figure><img class="photo" src="/assets/skycatcher/aos/hrpt-example.jpg" alt="Actual received image: Meteor-M2-4"><figcaption><strong>Meteor-M2-4</strong><p>HRPT · 20 Dec 2026</p></figcaption></figure></a></div>
</article><article class="channel" aria-label="SSTV image transmissions">
<div class="source"><svg viewBox="0 0 80 44" aria-hidden="true"><g stroke="currentColor" fill="none" stroke-width="1.4" transform="rotate(-12 40 22)"><path d="M33 10h14v24H33zM3 14h27v16H3zM50 14h27v16H50zM30 22h3M47 22h3M40 10V4M40 34v7M12 14v16M21 14v16M3 22h27M59 14v16M68 14v16M50 22h27"/></g></svg><h3>Amateur satellites</h3><p>SSTV image transmissions</p></div>
<div class="antenna"><figure><img class="photo" src="/assets/skycatcher/aos/skycatcher-mini.jpg" alt="Skycatcher-mini, actual station antenna"><figcaption><span class="freq">437 MHz</span><h3>Skycatcher-mini</h3><p>QFH · 436–438 MHz</p></figcaption></figure></div>
<div class="receiver"><strong>Yaesu FTM-310DRASP</strong><p>Recorded radio audio</p><strong>SSTV decoder</strong><p>Image decoding</p></div>
<div class="product"><a href="/sstv/images/anniversary.png"><figure><img class="photo" src="/assets/skycatcher/aos/sstv-example.jpg" alt="Actual received image: SO-50 anniversary card"><figcaption><strong>SO-50 anniversary card</strong><p>SSTV · 16 Dec 2026</p></figcaption></figure></a></div>
</article><div class="station-bottom"><span>Decoded captures are cataloged in the Skycatcher archive.</span><span><a href="/weather/">Weather</a> · <a href="/sstv/">SSTV</a> · <a href="/collages/">Collages</a></span></div></section>"""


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
    coastlines = coastline_catalog(root)
    used = set()
    notes = unavailable_coastlines(root, coastlines)
    notes_used = set()
    for row in weather:
        layer = coastlines.get(row['src'].lstrip('/'))
        if layer:
            require((row['width'],row['height'])==(layer['width'],layer['height']), 'Gallery coastline mismatch')
            row['coastline'] = layer
            used.add(layer['base'])
        note=notes.get(row['src'].lstrip('/'))
        if note:
            row['coastline_note']=note
            notes_used.add(row['src'].lstrip('/'))
    weather_blurb = WEATHER_BLURB
    if any(row['mode'].endswith('3.9 µm shortwave IR') for row in curated):
        weather_blurb += ' Shortwave IR images show qualitative contrast.'
    sstv, overlay = sstv_rows(root)
    remote = remote_sstv_events(root, (c['id'] for c in sstv))
    recent = hero(overlay) + '<section class="latest" aria-labelledby="latest"><h2 id="latest">Recent images</h2>'
    recent_rows = recent_captures(sstv + weather + [row for event in remote for row in event['rows']])
    recent += cards(recent_rows, home=True) + '</section>'
    def archive(title, blurb, rows, empty=''):
        return (f'<section class="archive-page">'
                f'<h1>{title}</h1><p class="archive-blurb">{blurb}</p>'
                + (cards(sorted_captures(rows)) if rows else f'<p>{empty}</p>') + '</section>')
    collages = collage_content(root, singles + curated, coastlines, used, notes, notes_used)
    require(used == set(coastlines), 'Coastline layer references non-gallery base')
    require(notes_used == set(notes), 'Unavailable coastline references non-gallery base')
    page_options = dict(assets=assets, ticker=station_ticker(root, assets, singles, curated, sstv))
    pages = {
        'index.html': page('home', recent, fixture, collages is not None, **page_options),
        'aos/index.html': page('aos', aos_content(root), fixture, collages is not None, **page_options),
        'weather/index.html': page('weather', archive('Weather archive', weather_blurb, weather), fixture, collages is not None, **page_options),
        'sstv/index.html': page('sstv', '<section class="archive-page"><h1>SSTV archive</h1>' +
                                sstv_archive_nav(len(sstv), sum(len(e['rows']) for e in remote)) +
                                f'<p class="archive-blurb">{SSTV_BLURB}</p>' +
                                (cards(sorted_captures(sstv)) if sstv else f'<p>{SSTV_EMPTY}</p>') + '</section>',
                                fixture, collages is not None, **page_options),
        'sstv/remote/index.html': page('sstv-remote', remote_sstv_content(remote, len(sstv)), fixture,
                                       collages is not None,
                                       remote_social=remote[0]['rows'][0] if remote else None, **page_options),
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
                                                 collages is not None, **page_options)
    if collages is not None:
        pages['collages/index.html'] = page('collages', collages, fixture, True, **page_options)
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
