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
