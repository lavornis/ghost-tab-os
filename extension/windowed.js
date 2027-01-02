// Each time bucket owns a full-height spacer. Order and selection always refer
// to the complete array. Only rows near the stage are materialized.
export function mountWindows(stage, sections, list, buildCard, scrollTop) {
  let frame = 0;
  let columns = 0;
  let stride = 0;
  const overscan = list ? 5 : 1;
  const top = () => stage.getBoundingClientRect().top;

  function paint() {
    frame = 0;
    const edge = top();
    const height = stage.clientHeight;
    const offsets = sections.map(({ grid }) => edge - grid.getBoundingClientRect().top);
    sections.forEach(({ grid, items, rows }, index) => {
      const first = Math.max(0, Math.floor(offsets[index] / stride) - overscan);
      const end = Math.min(Math.ceil(items.length / columns),
        Math.ceil((offsets[index] + height) / stride) + overscan);
      for (const [i, row] of rows) {
        if (i >= first && i < end) continue;
        row.remove();
        rows.delete(i);
      }
      // Preserve overlapping rows (image decoding, keyboard focus and drag targets).
      const before = document.createDocumentFragment();
      const after = document.createDocumentFragment();
      let tail = false;
      for (let i = first; i < end; i++) {
        if (rows.has(i)) {
          tail = true;
          continue;
        }
        const row = document.createElement('div');
        row.className = 'window-row';
        row.style.top = i * stride + 'px';
        for (let j = i * columns; j < Math.min(items.length, (i + 1) * columns); j++) {
          const card = buildCard(items[j]);
          card.dataset.itemId = items[j].id;
          card.setAttribute('role', 'listitem');
          card.setAttribute('aria-posinset', j + 1);
          card.setAttribute('aria-setsize', items.length);
          row.append(card);
        }
        rows.set(i, row);
        (tail ? after : before).append(row);
      }
      if (before.childElementCount) grid.prepend(before);
      if (after.childElementCount) grid.append(after);
    });
  }

  function resize() {
    const width = sections[0].grid.clientWidth;
    const next = list || document.body.classList.contains('sidepanel')
      ? 1 : Math.max(1, Math.floor((width + 15) / (264 + 15)));
    const step = list ? (width < 560 ? 114 : 80) : 322;
    if (columns !== next || stride !== step) {
      // Keep the first visible item in view across column-count changes.
      const edge = top();
      const anchor = columns && sections.find(({ grid }) => grid.getBoundingClientRect().bottom > edge);
      const offset = anchor && edge - anchor.grid.getBoundingClientRect().top;
      const item = anchor && Math.floor(offset / stride) * columns;
      columns = next;
      stride = step;
      for (const { grid, items, rows } of sections) {
        rows.clear();
        grid.replaceChildren();
        grid.style.setProperty('--columns', columns);
        grid.style.setProperty('--row-size', (stride - (list ? 7 : 15)) + 'px');
        grid.style.height = Math.ceil(items.length / columns) * stride + 'px';
      }
      if (!anchor) stage.scrollTop = scrollTop;
      else if (offset >= 0) stage.scrollTop += anchor.grid.getBoundingClientRect().top - edge
        + Math.floor(item / columns) * stride;
    }
    paint();
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(paint);
  }
  resize();
  const observer = new ResizeObserver(resize);
  observer.observe(stage);
  observer.observe(sections[0].grid);
  stage.addEventListener('scroll', schedule, { passive: true });
  return () => {
    observer.disconnect();
    stage.removeEventListener('scroll', schedule);
    cancelAnimationFrame(frame);
  };
}
