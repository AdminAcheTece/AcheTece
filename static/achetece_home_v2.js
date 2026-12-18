/* CP-HOME: presentation only; no search, authentication or support integration changes. */
(() => {
  'use strict';
  if (!document.body.classList.contains('achetece-home-v2')) return;
  const menu = document.querySelector('.home-v2-mobile-menu');
  if (menu) {
    menu.querySelectorAll('nav a').forEach(link => {
      link.addEventListener('click', () => { menu.open = false; });
    });
    // Do not retain an open mobile disclosure when switching to desktop.
    const mobileViewport = window.matchMedia('(max-width: 800px)');
    const closeOnDesktop = event => { if (!event.matches) menu.open = false; };
    if (mobileViewport.addEventListener) mobileViewport.addEventListener('change', closeOnDesktop);
    else if (mobileViewport.addListener) mobileViewport.addListener(closeOnDesktop);
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && menu.open) {
        menu.open = false;
        menu.querySelector('summary').focus();
      }
    });
    document.addEventListener('click', event => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
  }
  const panel = document.getElementById('achetece-atendimento');
  const summary = panel && panel.querySelector('summary');
  const searchRegion = document.querySelector('.home-v2-search-panel');
  if (!panel || !summary || !searchRegion) return;

  // Do not obscure existing search/results controls. The existing footer link
  // remains available; an intentionally opened support panel is never hidden.
  let pending = false;
  function update() {
    pending = false;
    const region = searchRegion.getBoundingClientRect();
    const button = summary.getBoundingClientRect();
    const intersects = region.top < button.bottom && region.bottom > button.top
      && region.left < button.right && region.right > button.left;
    panel.classList.toggle('home-v2-atendimento-recuado', !panel.open && intersects);
  }
  function schedule() {
    if (!pending) { pending = true; requestAnimationFrame(update); }
  }
  window.addEventListener('scroll', schedule, {passive: true});
  window.addEventListener('resize', schedule, {passive: true});
  panel.addEventListener('toggle', schedule);
  if ('ResizeObserver' in window) new ResizeObserver(schedule).observe(searchRegion);
  schedule();
})();
