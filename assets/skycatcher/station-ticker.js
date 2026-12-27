{
  const ticker = document.querySelector('.station-ticker');
  const entries = [...ticker.querySelectorAll('.station-ticker-entry')];
  const track = ticker.querySelector('.station-ticker-track');
  const control = ticker.querySelector('.station-ticker-control');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  const group = document.createElement('div');
  group.className = 'station-ticker-repeat';
  for (let index = 0; index < 4; index += 1) {
    group.append(...entries.map(entry => entry.cloneNode(true)));
  }
  track.append(group, group.cloneNode(true));

  // Keep a steady reading speed when the width of a phone changes.
  function syncDuration() {
    const distance = group.getBoundingClientRect().width;
    track.style.setProperty('--ticker-duration', (distance / 30) + 's');
  }
  syncDuration();
  new ResizeObserver(syncDuration).observe(group);

  let pausedByUser = false;
  function syncControl() {
    const motionAllowed = !reducedMotion.matches;
    ticker.toggleAttribute('data-playing', motionAllowed && !pausedByUser);
    control.hidden = !motionAllowed;
    control.setAttribute('aria-pressed', String(pausedByUser));
  }

  let onScreen = true;
  function syncSuspension() {
    ticker.toggleAttribute('data-suspended', !onScreen || document.hidden);
  }

  const observer = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    syncSuspension();
  });
  observer.observe(ticker);
  document.addEventListener('visibilitychange', syncSuspension);
  control.addEventListener('click', () => {
    pausedByUser = !pausedByUser;
    syncControl();
  });
  reducedMotion.addEventListener('change', syncControl);

  syncSuspension();
  syncControl();
}
