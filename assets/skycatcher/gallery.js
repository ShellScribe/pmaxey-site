const viewer = document.getElementById('capture-viewer');
const buttons = [...document.querySelectorAll('[data-coast-toggle]')];
const modalToggle = viewer?.querySelector('[data-coast-toggle]');
const STORE = 'skycatcher-coastlines-visible';
let coastlines = true;
try { coastlines = localStorage.getItem(STORE) !== 'off'; } catch {}
function updateCoastlines() {
  document.body.classList.toggle('coastlines-off', !coastlines);
  for (const button of buttons) {
    button.setAttribute('aria-pressed', String(coastlines));
    button.textContent = coastlines ? 'Coastlines on' : 'Coastlines off';
  }
}
for (const button of buttons) {
  if (button !== modalToggle) button.hidden = false;
  button.addEventListener('click', () => {
    coastlines = !coastlines;
    try { localStorage.setItem(STORE, coastlines ? 'on' : 'off'); } catch {}
    updateCoastlines();
  });
}
updateCoastlines();

if (typeof viewer?.showModal === 'function') {
  let opener = null;
  let baseReady = false;
  let overlayReady = false;
  const base = viewer.querySelector('.viewer-base');
  const overlay = viewer.querySelector('.viewer-coastline');
  const caption = viewer.querySelector('figcaption');
  function hideOverlay() {
    overlay.hidden = true;
    modalToggle.hidden = true;
  }
  function revealOverlay() {
    if (baseReady && overlayReady && base.naturalWidth === overlay.naturalWidth &&
        base.naturalHeight === overlay.naturalHeight && overlay.getAttribute('src')) {
      overlay.hidden = false;
      modalToggle.hidden = false;
    } else {
      hideOverlay();
    }
  }
  base.addEventListener('load', () => {
    baseReady = base.naturalWidth > 0;
    revealOverlay();
  });
  base.addEventListener('error', () => {
    baseReady = false;
    hideOverlay();
    caption.textContent = 'Image unavailable';
  });
  overlay.addEventListener('load', () => {
    overlayReady = overlay.naturalWidth > 0;
    revealOverlay();
  });
  overlay.addEventListener('error', () => {
    overlayReady = false;
    hideOverlay();
  });
  for (const link of document.querySelectorAll('.frame')) {
    link.addEventListener('click', (event) => {
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (link.querySelector('.image-unavailable')) return;
      event.preventDefault();
      opener = link;
      baseReady = overlayReady = false;
      hideOverlay();
      overlay.removeAttribute('src');
      base.alt = link.getAttribute('aria-label').replace(/^View /, '');
      const noteLabels = {'unavailable':'Coastline layer unavailable','no-coastline':'No coastline found in mapped swath','fixed-original':'Original image includes fixed outlines'};
      const label = link.dataset.coastQuality === 'approximate-stale' ? 'Approximate coastlines · older orbit data' : link.dataset.coastQuality === 'approximate' ? 'Approximate coastlines' : noteLabels[link.dataset.coastNote];
      caption.textContent = base.alt + (label ? ' · ' + label : '');
      base.src = link.href;
      if (link.dataset.fullCoast) overlay.src = link.dataset.fullCoast;
      viewer.showModal();
      // Cached images can load immediately. Verify both dimensions before reveal.
      baseReady = base.complete && base.naturalWidth > 0;
      overlayReady = !!link.dataset.fullCoast && overlay.complete && overlay.naturalWidth > 0;
      revealOverlay();
      updateCoastlines();
    });
  }
  viewer.addEventListener('close', () => {
    baseReady = overlayReady = false;
    hideOverlay();
    base.removeAttribute('src');
    overlay.removeAttribute('src');
    opener?.focus();
    opener = null;
  });
}

// The overlay must not hide an otherwise usable capture if its own asset fails.
for (const frame of document.querySelectorAll('.frame')) {
  const base = frame.querySelector('img:not(.coastline-layer)');
  const overlay = frame.querySelector('.coastline-layer');
  if (!base) continue;
  const unavailable = () => {
    if (frame.querySelector('.image-unavailable')) return;
    const note = document.createElement('span');
    note.className = 'image-unavailable';
    note.textContent = 'Image unavailable';
    base.hidden = true;
    if (overlay) overlay.hidden = true;
    frame.append(note);
  };
  base.addEventListener('error', unavailable, { once: true });
  if (base.complete && base.naturalWidth === 0) unavailable();
  if (overlay) {
    const check = () => {
      const valid = base.complete && overlay.complete && base.naturalWidth > 0 &&
        base.naturalWidth === overlay.naturalWidth && base.naturalHeight === overlay.naturalHeight;
      overlay.classList.toggle('layer-awaiting', !valid);
    };
    overlay.addEventListener('error', () => { overlay.hidden = true; }, { once: true });
    base.addEventListener('load', check);
    overlay.addEventListener('load', check);
    check();
  }
}
