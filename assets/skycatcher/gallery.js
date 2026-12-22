const viewer = document.getElementById('capture-viewer');
if (typeof viewer?.showModal === 'function') {
  let opener = null;
  for (const link of document.querySelectorAll('.frame')) {
    link.addEventListener('click', (event) => {
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      opener = link;
      viewer.querySelector('img').src = link.href;
      viewer.querySelector('img').alt = link.getAttribute('aria-label').replace(/^View /, '');
      viewer.querySelector('figcaption').textContent = viewer.querySelector('img').alt;
      viewer.showModal();
    });
  }
  viewer.addEventListener('close', () => {
    viewer.querySelector('img').removeAttribute('src');
    opener?.focus();
  });
}

// A broken thumbnail is a website state, not a partial satellite reception.
for (const image of document.querySelectorAll('.frame img')) {
  const unavailable = () => {
    const frame = image.closest('.frame');
    if (frame.querySelector('.image-unavailable')) return;
    const note = document.createElement('span');
    note.className = 'image-unavailable';
    note.textContent = 'Image unavailable';
    image.hidden = true;
    frame.append(note);
  };
  image.addEventListener('error', unavailable, { once: true });
  if (image.complete && image.naturalWidth === 0) unavailable();
}

// Recent capture links all open the original image, regardless of reception mode.
for (const link of document.querySelectorAll('.home .latest .full-resolution')) {
  if (link.textContent.trim() !== 'Full resolution') continue;
  link.textContent = 'Open image';
  const label = link.getAttribute('aria-label');
  if (label) link.setAttribute('aria-label', label.replace(/^Full resolution:/, 'Open image:'));
}
