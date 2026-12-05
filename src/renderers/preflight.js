async () => {
  await document.fonts.ready;
  await Promise.all([...document.images].map(image => image.decode()));
  for (const image of document.querySelectorAll('.photo img')) {
    if (image.naturalWidth * 3 !== image.naturalHeight * 2) throw Error('Expected a 2:3 optimized portrait');
  }
  for (const card of document.querySelectorAll('.card')) {
    const copy = card.querySelector('.copy');
    const frame = copy.getBoundingClientRect();
    const margins = 0.6;
    let failures;
    for (let step = 0; step <= 4; step++) {
      copy.style.setProperty('--display', (27 - step) + 'pt');
      copy.style.setProperty('--description', (10 - .25 * step) + 'pt');
      copy.style.setProperty('--body', (10 - .25 * step) + 'pt');
      failures = [];
      for (const el of copy.querySelectorAll('.title,.metadata,.metadata span,.description,li')) {
        const rect = el.getBoundingClientRect();
        if (rect.right > frame.right + margins || rect.left < frame.left - margins ||
            rect.bottom > frame.bottom + margins || rect.top < frame.top - margins) {
          failures.push(el.closest('ul, ol')?.className || el.className);
        }
      }
      if (!failures.length) break;
    }
    if (failures.length) throw Error('Print overflow for ' + card.dataset.recipe + ' in ' + [...new Set(failures)] + ' at the 9 pt minimum');
  }
}
