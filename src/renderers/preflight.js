async () => {
  await document.fonts.ready;
  await Promise.all([...document.images].map(image => image.decode()));
  for (const image of document.querySelectorAll('.photo img')) {
    if (image.naturalWidth * 3 !== image.naturalHeight * 2) throw Error('Expected a 2:3 optimized portrait');
  }
  const overflows = [];
  for (const card of document.querySelectorAll('.card')) {
    const copy = card.querySelector('.copy');
    const copyFrame = copy.getBoundingClientRect();
    const columnsFrame = card.querySelector('.columns').getBoundingClientRect();
    const items = card.querySelectorAll('.title,.metadata,.metadata span,.description,.group-title,li');
    const tolerance = 0.6;
    const failures = new Set();
    for (let step = 0; step <= 4; step++) {
      card.style.setProperty('--fit-step', String(step));
      failures.clear();
      for (const el of items) {
        const frame = copy.contains(el) ? copyFrame : columnsFrame;
        const rect = el.getBoundingClientRect();
        if (rect.right > frame.right + tolerance || rect.left < frame.left - tolerance ||
            rect.bottom > frame.bottom + tolerance || rect.top < frame.top - tolerance) {
          failures.add(el.closest('ul, ol')?.className || el.className);
        }
      }
      if (!failures.size) break;
    }
    if (failures.size) overflows.push({id: card.dataset.recipe, areas: [...failures]});
  }
  return overflows;
}
