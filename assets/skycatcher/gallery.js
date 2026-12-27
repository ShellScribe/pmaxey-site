const viewer = document.getElementById('capture-viewer');
const modalToggle = viewer?.querySelector('[data-coast-toggle]');
const buttons = [...document.querySelectorAll('[data-coast-toggle][data-coast-key]')];
const frames = [...document.querySelectorAll('.frame')];
const STORE = 'skycatcher-coastlines-image:';
const states = new Map();
const buttonFor = (frame) => frame.closest('.card, .mosaic-view')?.querySelector('[data-coast-toggle]');
const keyFor = (frame) => frame.dataset.coastKey || buttonFor(frame)?.dataset.coastKey;
function isOn(key) {
  if (!key) return false;
  if (!states.has(key)) {
    let on = true;
    try { on = localStorage.getItem(STORE + key) !== 'off'; } catch {}
    states.set(key, on);
  }
  return states.get(key);
}
function setButton(button, key) {
  const on = isOn(key);
  if (button.dataset.coastUnavailable === 'true') {
    button.setAttribute('aria-pressed', 'false');
    button.textContent = 'Coastlines unavailable';
    return;
  }
  button.setAttribute('aria-pressed', String(on));
  button.textContent = on ? 'Coastlines on' : 'Coastlines off';
}
let activeKey = null;
let refreshViewer = () => {};
function updateImage(key) {
  for (const button of buttons) {
    if (button.dataset.coastKey === key) setButton(button, key);
  }
  for (const frame of frames) {
    if (keyFor(frame) === key) frame.classList.toggle('coastlines-off', !isOn(key));
  }
  if (activeKey === key && modalToggle) {
    setButton(modalToggle, key);
    refreshViewer();
  }
}
function toggle(key) {
  if (!key) return;
  const on = !isOn(key);
  states.set(key, on);
  try {
    if (on) localStorage.removeItem(STORE + key);
    else localStorage.setItem(STORE + key, 'off');
  } catch {}
  updateImage(key);
}
for (const button of buttons) {
  const key = button.dataset.coastKey;
  button.hidden = false;
  button.disabled = true;
  setButton(button, key);
  button.addEventListener('click', () => { if (!button.disabled) toggle(key); });
}
if (modalToggle) modalToggle.addEventListener('click', () => { if (!modalToggle.hidden) toggle(activeKey); });

if (typeof viewer?.showModal === 'function') {
  let opener = null;
  let baseReady = false;
  let overlayReady = false;
  const base = viewer.querySelector('.viewer-base');
  const overlay = viewer.querySelector('.viewer-coastline');
  const caption = viewer.querySelector('figcaption');
  const status = viewer.querySelector('.viewer-status');
  function setViewerStatus(message) {
    if (!status) return;
    status.hidden = !message;
    status.textContent = message;
  }
  function hideOverlay() {
    overlay.hidden = true;
    modalToggle.hidden = true;
  }
  function revealOverlay() {
    if (activeKey && baseReady && overlayReady && base.naturalWidth === overlay.naturalWidth &&
        base.naturalHeight === overlay.naturalHeight && overlay.getAttribute('src')) {
      overlay.hidden = !isOn(activeKey);
      modalToggle.hidden = false;
      setButton(modalToggle, activeKey);
    } else {
      hideOverlay();
    }
  }
  refreshViewer = revealOverlay;
  base.addEventListener('load', () => { baseReady = base.naturalWidth > 0; setViewerStatus(''); revealOverlay(); });
  base.addEventListener('error', () => {
    baseReady = false; hideOverlay();
    if (status) setViewerStatus('Image unavailable. Close and try opening the original, or reload the page.');
    else caption.textContent = 'Image unavailable';
  });
  overlay.addEventListener('load', () => { overlayReady = overlay.naturalWidth > 0; revealOverlay(); });
  overlay.addEventListener('error', () => { overlayReady = false; hideOverlay(); });
  for (const link of frames) {
    link.addEventListener('click', (event) => {
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (link.querySelector('.image-unavailable')) return;
      event.preventDefault();
      opener = link;
      activeKey = link.dataset.fullCoast ? keyFor(link) : null;
      modalToggle.setAttribute('aria-label', 'Coastlines for ' + link.getAttribute('aria-label').replace(/^View /, ''));
      baseReady = overlayReady = false;
      hideOverlay();
      overlay.removeAttribute('src');
      base.alt = link.getAttribute('aria-label').replace(/^View /, '');
      const noteLabels = {'unavailable':'Coastline layer unavailable','no-coastline':'No coastline found in mapped swath','fixed-original':'Original image includes fixed outlines'};
      const label = ['approximate', 'approximate-stale'].includes(link.dataset.coastQuality) ? 'Approximate coastlines' : noteLabels[link.dataset.coastNote];
      caption.textContent = base.alt + (label ? ' · ' + label : '');
      if (status) {
        viewer.setAttribute('aria-label', 'Image: ' + base.alt);
        setViewerStatus('Loading image…');
      }
      base.src = link.href;
      if (link.dataset.fullCoast) overlay.src = link.dataset.fullCoast;
      viewer.showModal();
      baseReady = base.complete && base.naturalWidth > 0;
      overlayReady = !!link.dataset.fullCoast && overlay.complete && overlay.naturalWidth > 0;
      if (baseReady) setViewerStatus('');
      revealOverlay();
    });
  }
  viewer.addEventListener('close', () => {
    activeKey = null;
    baseReady = overlayReady = false;
    hideOverlay();
    base.removeAttribute('src');
    overlay.removeAttribute('src');
    setViewerStatus('');
    if (status) viewer.setAttribute('aria-label', 'Full capture');
    opener?.focus();
    opener = null;
  });
}

// Each thumbnail owns its readiness and toggle state, independent of other images.
for (const frame of frames) {
  const base = frame.querySelector('img:not(.coastline-layer)');
  const overlay = frame.querySelector('.coastline-layer');
  const button = buttonFor(frame);
  const key = keyFor(frame);
  if (key) frame.classList.toggle('coastlines-off', !isOn(key));
  if (!base) continue;
  const unavailable = () => {
    if (frame.querySelector('.image-unavailable')) return;
    const note = document.createElement('span');
    note.className = 'image-unavailable';
    note.textContent = document.body?.classList.contains('sstv') ? 'Image unavailable. Try reloading.' : 'Image unavailable';
    base.hidden = true;
    if (overlay) overlay.hidden = true;
    if (button) { button.disabled = true; button.dataset.coastUnavailable = 'true'; setButton(button, key); }
    frame.append(note);
  };
  base.addEventListener('error', unavailable, { once: true });
  if (base.complete && base.naturalWidth === 0) unavailable();
  if (overlay) {
    const check = () => {
      const valid = base.complete && overlay.complete && base.naturalWidth > 0 &&
        base.naturalWidth === overlay.naturalWidth && base.naturalHeight === overlay.naturalHeight;
      overlay.classList.toggle('layer-awaiting', !valid);
      if (button) {
        button.disabled = !valid;
        if (base.complete && overlay.complete && !valid) button.dataset.coastUnavailable = 'true';
        else if (valid) delete button.dataset.coastUnavailable;
        setButton(button, key);
      }
    };
    overlay.addEventListener('error', () => { overlay.hidden = true; if (button) { button.disabled = true; button.dataset.coastUnavailable = 'true'; setButton(button, key); } }, { once: true });
    base.addEventListener('load', check);
    overlay.addEventListener('load', check);
    check();
  }
}

// A scrollable tape rather than a marquee: all items remain reachable by
// touch, keyboard, and assistive technology. Pause or reduced-motion is static.
const ticker = document.querySelector?.('.station-ticker');
if (ticker) {
  const lane = ticker.querySelector('.ticker-window');
  const control = ticker.querySelector('.ticker-pause');
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function expireEvents() {
    for (const event of ticker.querySelectorAll('[data-expiry]')) {
      event.hidden = Date.now() >= Date.parse(event.dataset.expiry);
    }
  }
  expireEvents();
  let paused = motion.matches, hovering = false, focused = false;
  let last = null, position = lane.scrollLeft;
  function updateControl() { control.textContent = paused ? 'Play' : 'Pause'; }
  control.hidden = false;
  updateControl();
  control.addEventListener('click', () => { paused = !paused; position = lane.scrollLeft; updateControl(); });
  motion.addEventListener('change', e => { paused = e.matches; updateControl(); });
  lane.addEventListener('pointerenter', () => { hovering = true; });
  lane.addEventListener('pointerleave', () => { hovering = false; position = lane.scrollLeft; });
  lane.addEventListener('focusin', () => { focused = true; });
  lane.addEventListener('focusout', () => { focused = false; position = lane.scrollLeft; });
  lane.addEventListener('touchstart', () => { paused = true; updateControl(); }, {passive: true});
  lane.addEventListener('wheel', () => { paused = true; updateControl(); }, {passive: true});
  let waitUntil = 0;
  function tick(now) {
    if (last === null) waitUntil = now + 1600;
    const dt = Math.min(now - (last ?? now), 50); last = now;
    const max = lane.scrollWidth - lane.clientWidth;
    if (!paused && !hovering && !focused && !document.hidden && max > 0 && now > waitUntil) {
      position += dt * .035;
      if (position >= max) {
        lane.scrollLeft = max;
        position = -1;
        waitUntil = now + 1800;
      } else if (position < 0) { position = 0; lane.scrollLeft = 0; }
      else lane.scrollLeft = position;
    } else if (paused || hovering || focused) position = lane.scrollLeft;
    window.requestAnimationFrame(tick);
  }
  window.requestAnimationFrame(tick);
  window.setInterval(expireEvents, 60000);
}
