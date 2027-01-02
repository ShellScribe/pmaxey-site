import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

test('stock MSU-MR 124 HRPT may disclose stale orbit and approximate boundaries, not arbitrary captions', () => {
  const renderer=fileURLToPath(new URL('../render-skycatcher.py',import.meta.url));
  const script=String.raw`
import pathlib, tempfile, importlib.util, sys, json, struct, zlib
spec=importlib.util.spec_from_file_location('renderer',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def chunk(tag,data):
 return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\xff'*6)*2))+chunk(b'IEND',b'')
with tempfile.TemporaryDirectory() as tmp:
 root=pathlib.Path(tmp)
 ident='2027-01-01-meteor-m2-4-rx-'+'0'*20
 directory=root/'weather/hrpt'; directory.mkdir(parents=True)
 (directory/(ident+'.png')).write_bytes(png)
 label='MSU-MR 124 false color · stale orbital data, approximate boundaries'
 row={'id':ident,'satellite':'Meteor M2-4','capture_date':'2027-01-01','product':label,'width':2,'height':2}
 manifest=root/'weather/hrpt.json'
 def write():manifest.write_text(json.dumps({'schema':1,'captures':[row]}))
 write(); result=m.hrpt_rows(root)
 assert len(result)==1 and result[0]['product']==label and label in result[0]['mode']
 for rejected in ['MSU-MR 124 false color · anything',label+' arbitrary', '<b>unexpected</b>']:
  row['product']=rejected;write()
  try:m.hrpt_rows(root)
  except ValueError as e:assert 'Invalid HRPT product label' in str(e)
  else:raise AssertionError('expected caption rejection')
print('exact stale HRPT label validated')
`;
  assert.match(execFileSync('python3',['-B','-c',script,renderer],{encoding:'utf8'}),/validated/);
});
