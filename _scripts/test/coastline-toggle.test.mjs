import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

test('per-image toggles, modal sync, independent persistence and errors',()=>{
 const script=readFileSync(new URL('../../assets/skycatcher/gallery.js',import.meta.url),'utf8');
 function el(init={}){
  const attrs=new Map(),listeners=new Map(),cl=new Set();
  return {hidden:false,complete:false,naturalWidth:0,naturalHeight:0,attrs,listeners,children:[],dataset:{},
   setAttribute(k,v){attrs.set(k,String(v));},getAttribute(k){return attrs.get(k)??null},removeAttribute(k){attrs.delete(k);if(k==='src'){this.complete=false;this.naturalWidth=0;this.naturalHeight=0;}},
   set src(v){attrs.set('src',v);this.complete=false;this.naturalWidth=0;this.naturalHeight=0;},get src(){return attrs.get('src')},
   addEventListener(k,f){const list=listeners.get(k)||[];list.push(f);listeners.set(k,list)},trigger(k,e={}){for(const f of listeners.get(k)||[])f(e)},
   classList:{toggle(k,v){v?cl.add(k):cl.delete(k)},contains(k){return cl.has(k)}},
   append(x){this.children.push(x)},focus(){this.focused=true},...init};
 }
 function card(key){
  const base=el({complete:true,naturalWidth:10,naturalHeight:20}),coast=el({complete:true,naturalWidth:10,naturalHeight:20});
  const button=el({hidden:true,dataset:{coastKey:key}});
  const wrapper={querySelector:()=>button};
  const frame=el({href:'https://example.test/'+key+'?v=one',dataset:{fullCoast:'/coast-'+key+'?v=two',coastKey:key,coastQuality:'approximate'},closest(){return wrapper},querySelector(k){if(k==='img:not(.coastline-layer)')return base;if(k==='.coastline-layer')return coast;if(k==='.image-unavailable')return this.children.find(x=>x.className==='image-unavailable')||null}});
  frame.setAttribute('aria-label','View '+key);return {base,coast,button,frame};
 }
 const first=card('base-a.png'),second=card('base-b.png');
 const modalButton=el({hidden:true}),modalBase=el(),modalOverlay=el(),caption=el();
 const viewer=el({showModal(){this.open=true},querySelector(k){return ({'[data-coast-toggle]':modalButton,'.viewer-base':modalBase,'.viewer-coastline':modalOverlay,figcaption:caption})[k]}});
 const storage=new Map([['skycatcher-coastlines-visible','off']]);
 vm.runInNewContext(script,{document:{getElementById:()=>viewer,querySelectorAll:k=>k==='[data-coast-toggle][data-coast-key]'?[first.button,second.button]:[first.frame,second.frame],createElement:()=>el()},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}});
 assert.equal(first.button.hidden,false);assert.equal(modalButton.hidden,true);assert.equal(first.coast.hidden,false);
 assert.equal(first.frame.classList.contains('coastlines-off'),false);
 first.button.trigger('click');assert.equal(first.frame.classList.contains('coastlines-off'),true);assert.equal(second.frame.classList.contains('coastlines-off'),false);
 assert.equal(storage.get('skycatcher-coastlines-image:base-a.png'),'off');assert.equal(storage.get('skycatcher-coastlines-image:base-b.png'),undefined);
 first.frame.trigger('click',{button:0,preventDefault(){}});assert.equal(viewer.open,true);assert.equal(modalOverlay.hidden,true);
 modalBase.naturalWidth=10;modalBase.naturalHeight=20;modalBase.complete=true;modalBase.trigger('load');
 assert.equal(modalOverlay.hidden,true);modalOverlay.naturalWidth=10;modalOverlay.naturalHeight=20;modalOverlay.complete=true;modalOverlay.trigger('load');
 assert.equal(modalOverlay.hidden,true);assert.equal(modalButton.hidden,false);assert.match(caption.textContent,/Approximate/);assert.equal(modalButton.getAttribute('aria-pressed'),'false');
 modalButton.trigger('click');assert.equal(modalOverlay.hidden,false);assert.equal(first.frame.classList.contains('coastlines-off'),false);assert.equal(first.button.getAttribute('aria-pressed'),'true');assert.equal(second.button.getAttribute('aria-pressed'),'true');
 second.button.trigger('click');assert.equal(second.frame.classList.contains('coastlines-off'),true);assert.equal(modalOverlay.hidden,false);
 modalOverlay.trigger('error');assert.equal(modalOverlay.hidden,true);assert.equal(modalBase.hidden,false);
 viewer.trigger('close');assert.equal(modalOverlay.getAttribute('src'),null);assert.equal(first.frame.focused,true);
 first.coast.trigger('error');assert.equal(first.coast.hidden,true);assert.equal(first.base.hidden,false);assert.equal(first.button.disabled,true);assert.equal(second.button.disabled,false);
 delete first.frame.dataset.fullCoast;delete first.frame.dataset.coastQuality;first.frame.dataset.coastNote='fixed-original';
 first.frame.trigger('click',{button:0,preventDefault(){}});assert.equal(caption.textContent,'base-a.png');assert.equal(modalButton.hidden,true);viewer.trigger('close');
 first.base.trigger('error');assert.equal(first.base.hidden,true);assert.equal(first.frame.children[0].textContent,'Image unavailable');
});
