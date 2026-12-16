/* deck.js: a small accessibility layer for an HTML slide deck.

   Markup it expects (see deck.html):
     <main id="deck-stage" tabindex="-1">
       <section class="slide" id="slide-1" aria-roledescription="slide" aria-labelledby="...">...</section>
     </main>
     buttons with data-deck="prev" | "next" | "contents" | "reading" | "close",
     <dialog id="deck-contents">, an element with role="status" (id deck-status),
     and an element with class deck-position for the visible counter.

   What it does:
     - shows one slide at a time (the others get the hidden attribute, so assistive
       technology skips them too) and keeps the slide number in the address (#slide-3);
     - ArrowRight/PageDown and ArrowLeft/PageUp change slides, Home/End go to the ends,
       but never while focus is in a text field, slider, select or other widget;
       Space and Enter are left alone, so a focused button does what it says;
     - announces "Slide 3 of 12: Title" in the status region on every change;
     - a Contents dialog (native <dialog>, modal): focus moves in, Escape closes it,
       focus returns to the button that opened it;
     - a reading view (button, or ?view=reading in the address): every slide in one
       scrolling page, answers revealed, presentation controls hidden;
     - reveal buttons (class "reveal", aria-controls pointing at hidden content) toggle
       aria-expanded; reading view and printing show all revealed content;
     - no single-letter shortcuts (if you add any, add an off switch: WCAG 2.1.4). */
(() => {
  'use strict';
  const stage = document.getElementById('deck-stage');
  if (!stage) return;
  const slides = [...stage.querySelectorAll('.slide')];
  const status = document.getElementById('deck-status');
  const position = document.querySelector('.deck-position');
  const contents = document.getElementById('deck-contents');
  const readingButton = document.querySelector('[data-deck="reading"]');
  let current = 0;
  let opener = null;

  const titleOf = slide => {
    const heading = slide.querySelector('h1, h2, h3, [role="heading"]');
    return heading ? heading.textContent.replace(/\s+/g, ' ').trim() : slide.getAttribute('aria-label') || '';
  };
  const reading = () => document.body.classList.contains('deck-reading');

  function show(index, announce = true) {
    current = Math.max(0, Math.min(slides.length - 1, index));
    slides.forEach((slide, i) => { slide.hidden = !reading() && i !== current; });
    if (position) position.textContent = `${current + 1} / ${slides.length}`;
    const prev = document.querySelector('[data-deck="prev"]');
    const next = document.querySelector('[data-deck="next"]');
    if (prev) prev.disabled = current === 0;
    if (next) next.disabled = current === slides.length - 1;
    const hash = '#' + slides[current].id;
    if (!reading() && location.hash !== hash) history.replaceState(null, '', hash);
    if (announce && status) status.textContent = `Slide ${current + 1} of ${slides.length}: ${titleOf(slides[current])}`;
  }

  // Reveal buttons: <button class="reveal" aria-expanded="false" aria-controls="id">.
  function setReveal(button, open) {
    const target = document.getElementById(button.getAttribute('aria-controls'));
    if (!target) return;
    target.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (button.dataset.showLabel && button.dataset.hideLabel) button.textContent = open ? button.dataset.hideLabel : button.dataset.showLabel;
  }
  const reveals = [...document.querySelectorAll('button.reveal[aria-controls]')];
  reveals.forEach(button => {
    button.dataset.showLabel = button.dataset.showLabel || button.textContent.trim();
    button.dataset.hideLabel = button.dataset.hideLabel || button.textContent.trim().replace(/^Show\b/, 'Hide');
    setReveal(button, button.getAttribute('aria-expanded') === 'true');
    button.addEventListener('click', () => setReveal(button, button.getAttribute('aria-expanded') !== 'true'));
  });
  let savedReveals = null;
  function revealAll(on) {
    if (on) {
      if (!savedReveals) savedReveals = reveals.map(b => b.getAttribute('aria-expanded') === 'true');
      reveals.forEach(b => setReveal(b, true));
    } else if (savedReveals) {
      reveals.forEach((b, i) => setReveal(b, savedReveals[i]));
      savedReveals = null;
    }
  }

  function setReading(on) {
    document.body.classList.toggle('deck-reading', on);
    if (readingButton) {
      readingButton.setAttribute('aria-pressed', String(on));
    }
    revealAll(on);
    slides.forEach((slide, i) => { slide.hidden = !on && i !== current; });
    if (status) status.textContent = on ? 'Reading view: all slides in one page.' : `Presentation view. Slide ${current + 1} of ${slides.length}: ${titleOf(slides[current])}`;
    if (!on) show(current, false);
  }

  // Keys that change slides. Leave every key alone inside controls that use it.
  const ownsKeys = 'input, textarea, select, [contenteditable=""], [contenteditable="true"], [role="slider"], ' +
    '[role="spinbutton"], [role="tablist"], [role="menu"], [role="listbox"], [role="grid"], audio, video, iframe';
  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || reading()) return;
    if (contents && contents.open) return;
    if (event.target instanceof Element && event.target.closest(ownsKeys)) return;
    const moves = { ArrowRight: 1, PageDown: 1, ArrowLeft: -1, PageUp: -1 };
    if (event.key in moves) show(current + moves[event.key]);
    else if (event.key === 'Home') show(0);
    else if (event.key === 'End') show(slides.length - 1);
    else return;
    event.preventDefault();
  });

  document.addEventListener('click', event => {
    const button = event.target instanceof Element ? event.target.closest('[data-deck]') : null;
    if (!button) return;
    const action = button.dataset.deck;
    if (action === 'next') show(current + 1);
    else if (action === 'prev') show(current - 1);
    else if (action === 'reading') setReading(!reading());
    else if (action === 'contents' && contents) { opener = button; contents.showModal(); }
    else if (action === 'close' && contents) contents.close();
  });

  // Contents: one link per slide, built from the slide headings.
  if (contents) {
    const list = contents.querySelector('ol');
    if (list && !list.children.length) {
      slides.forEach((slide, i) => {
        const item = document.createElement('li');
        const link = document.createElement('a');
        link.href = '#' + slide.id;
        link.textContent = titleOf(slide) || `Slide ${i + 1}`;
        item.append(link);
        list.append(item);
      });
    }
    contents.addEventListener('click', event => {
      const link = event.target instanceof Element ? event.target.closest('a[href^="#"]') : null;
      if (!link) return;
      event.preventDefault();
      const index = slides.findIndex(s => '#' + s.id === link.getAttribute('href'));
      opener = null;
      contents.close();
      if (index >= 0) {
        if (reading()) slides[index].scrollIntoView();
        show(index);
        stage.focus();
      }
    });
    contents.addEventListener('close', () => {
      if (opener && opener.isConnected) opener.focus();
      opener = null;
    });
  }

  window.addEventListener('hashchange', () => {
    const index = slides.findIndex(s => '#' + s.id === location.hash);
    if (index >= 0 && index !== current) show(index);
  });

  // Printing: every slide, every answer, one slide per page (see deck.css).
  window.addEventListener('beforeprint', () => { slides.forEach(s => { s.hidden = false; }); revealAll(true); });
  window.addEventListener('afterprint', () => { if (!reading()) revealAll(false); show(current, false); });

  const start = slides.findIndex(s => '#' + s.id === location.hash);
  show(start >= 0 ? start : 0, false);
  if (new URLSearchParams(location.search).get('view') === 'reading') setReading(true);
})();
