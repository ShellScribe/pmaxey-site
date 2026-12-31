import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

test('strict coastline sidecar validates matching RGBA dimensions/digests and rejects stale or unsafe assets', () => {
  const renderer=fileURLToPath(new URL('../render-skycatcher.py',import.meta.url));
  const script=String.raw`
import importlib.util, tempfile, pathlib, struct, zlib, hashlib, json, sys
spec=importlib.util.spec_from_file_location('renderer',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def chunk(tag,payload):
 return struct.pack('>I',len(payload))+tag+payload+struct.pack('>I',zlib.crc32(tag+payload))
def png(w,h,ctype=6,alpha="mixed"):
 channels=4 if ctype==6 else 3
 rows=[bytearray(w*channels) for _ in range(h)]
 if ctype==6:
  if alpha=='mixed':rows[0][3]=255
  if alpha=='opaque':
   for row in rows:row[3::4]=b'\xff'*w
 raw=b''.join(b'\0'+row for row in rows)
 return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,ctype,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
def digest(x):return hashlib.sha256(x).hexdigest()
def reject(fn):
 try:fn()
 except (ValueError,TypeError):return
 raise AssertionError('expected rejection')
with tempfile.TemporaryDirectory() as tmp:
 root=pathlib.Path(tmp)
 assert m.coastline_catalog(root)=={}
 base='weather/lrpt/real.png';layer='assets/skycatcher/coastlines/'+'a'*32+'.png'
 (root/base).parent.mkdir(parents=True);(root/layer).parent.mkdir(parents=True)
 a=png(4,3,2);b=png(4,3)
 (root/base).write_bytes(a);(root/layer).write_bytes(b)
 data={'schema':1,'layers':[{'base':base,'layer':layer,'width':4,'height':3,'base_sha256':digest(a),'layer_sha256':digest(b),'quality':'approximate'}]}
 manifest=root/m.COAST_CATALOG
 def write():manifest.write_text(json.dumps(data))
 write();assert list(m.coastline_catalog(root))==[base]
 assert '?v='+digest(a)[:12] in m.versioned_base('/'+base,data['layers'][0])
 assert 'aria-hidden="true"' in m.coastline_image(data['layers'][0])
 assert 'Approximate coastlines' in m.coastline_label(data['layers'][0])
 assert m.coastline_label(None, 'fixed-original')==''
 assert 'Coastline layer unavailable' in m.coastline_label(None, 'unavailable')
 assert 'No coastline found' in m.coastline_label(None, 'no-coastline')
 assert 'fixed-original' in m.coastline_data(None, 'fixed-original')
 (root/base).write_bytes(png(4,4,2));reject(lambda:m.coastline_catalog(root));(root/base).write_bytes(a)
 (root/layer).write_bytes(png(3,4));data['layers'][0]['layer_sha256']=digest((root/layer).read_bytes());write();reject(lambda:m.coastline_catalog(root))
 (root/layer).write_bytes(png(4,3,2));data['layers'][0]['layer_sha256']=digest((root/layer).read_bytes());write();reject(lambda:m.coastline_catalog(root))
 for alpha in ('empty','opaque'):
  payload=png(4,3,alpha=alpha);(root/layer).write_bytes(payload);data['layers'][0]['layer_sha256']=digest(payload);write();reject(lambda:m.coastline_catalog(root))
 (root/layer).write_bytes(b);data['layers'][0]['layer_sha256']=digest(b);write()
 data['layers'].append(dict(data['layers'][0]));write();reject(lambda:m.coastline_catalog(root));data['layers'].pop();write()
 (root/layer).parent.joinpath('unlisted.png').write_bytes(b);reject(lambda:m.coastline_catalog(root))
 print('strict coastline sidecar validated')
`;
  assert.match(execFileSync('python3',['-B','-c',script,renderer],{encoding:'utf8'}),/validated/);
});
