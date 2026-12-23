import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

test('global and modal toggles, dimensions and independent errors',()=>{
 const script=readFileSync(new URL('../../assets/skycatcher/gallery.js',import.meta.url),'utf8');
 function el(init={}){
  const attrs=new Map(),listeners=new Map(),cl=new Set();
  return {hidden:false,complete:false,naturalWidth:0,naturalHeight:0,attrs,listeners,children:[],
   setAttribute(k,v){attrs.set(k,String(v));},getAttribute(k){return attrs.get(k)??null},removeAttribute(k){attrs.delete(k);if(k==='src'){this.complete=false;this.naturalWidth=0;this.naturalHeight=0;}},
   set src(v){attrs.set('src',v);this.complete=false;this.naturalWidth=0;this.naturalHeight=0;},get src(){return attrs.get('src')},
   addEventListener(k,f){listeners.set(k,f)},trigger(k,e={}){listeners.get(k)?.(e)},
   classList:{toggle(k,v){v?cl.add(k):cl.delete(k)},contains(k){return cl.has(k)}},
   append(x){this.children.push(x)},focus(){this.focused=true},...init};
 }
 const base=el({complete:true,naturalWidth:10,naturalHeight:20}),coast=el({complete:true,naturalWidth:10,naturalHeight:20});
 const pageButton=el({hidden:true}),modalButton=el({hidden:true}),modalBase=el(),modalOverlay=el(),caption=el();
 const viewer=el({showModal(){this.open=true},querySelector(k){return ({'[data-coast-toggle]':modalButton,'.viewer-base':modalBase,'.viewer-coastline':modalOverlay,figcaption:caption})[k]}});
 const frame=el({href:'https://example.test/base.png?v=one',dataset:{fullCoast:'/coast.png?v=two',coastQuality:'approximate'},querySelector(k){if(k==='img:not(.coastline-layer)')return base;if(k==='.coastline-layer')return coast;if(k==='.image-unavailable')return this.children.find(x=>x.className==='image-unavailable')||null}});
 frame.setAttribute('aria-label','View Meteor M2-3');
 const body=el();const storage=new Map();
 vm.runInNewContext(script,{document:{body,getElementById:()=>viewer,querySelectorAll:k=>k==='[data-coast-toggle]'?[pageButton,modalButton]:[frame],createElement:()=>el()},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)}});
 assert.equal(pageButton.hidden,false);assert.equal(modalButton.hidden,true);assert.equal(coast.hidden,false);
 pageButton.trigger('click');assert.equal(body.classList.contains('coastlines-off'),true);assert.equal(storage.get('skycatcher-coastlines-visible'),'off');
 pageButton.trigger('click');assert.equal(body.classList.contains('coastlines-off'),false);
 frame.trigger('click',{button:0,preventDefault(){}});assert.equal(viewer.open,true);assert.equal(modalOverlay.hidden,true);
 modalBase.naturalWidth=10;modalBase.naturalHeight=20;modalBase.complete=true;modalBase.trigger('load');
 assert.equal(modalOverlay.hidden,true);modalOverlay.naturalWidth=10;modalOverlay.naturalHeight=20;modalOverlay.complete=true;modalOverlay.trigger('load');
 assert.equal(modalOverlay.hidden,false);assert.equal(modalButton.hidden,false);assert.match(caption.textContent,/Approximate/);
 modalButton.trigger('click');assert.equal(body.classList.contains('coastlines-off'),true);assert.equal(pageButton.getAttribute('aria-pressed'),'false');
 modalOverlay.trigger('error');assert.equal(modalOverlay.hidden,true);assert.equal(modalBase.hidden,false);
 viewer.trigger('close');assert.equal(modalOverlay.getAttribute('src'),null);assert.equal(frame.focused,true);
 coast.trigger('error');assert.equal(coast.hidden,true);assert.equal(base.hidden,false);
 base.trigger('error');assert.equal(base.hidden,true);assert.equal(frame.children[0].textContent,'Image unavailable');
});
