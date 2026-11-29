async () => {
  await Promise.all([document.fonts.load('16px CardDisplay'), document.fonts.load('16px CardText')]);
  await document.fonts.ready;
  if (![...document.fonts].every(face => face.status === 'loaded')) throw Error('Print font unavailable');
  await Promise.all([...document.images].map(image => image.decode()));
  for (const image of document.querySelectorAll('.photo img')) {
    if (image.naturalWidth * 3 !== image.naturalHeight * 2) throw Error('Expected a 2:3 optimized portrait');
  }
  const results = [];
  for (const card of document.querySelectorAll('.card')) {
    const copy = card.querySelector('.copy');
    const frame = copy.getBoundingClientRect();
    const margins = 0.6;
    let failures;
    for (let step = 0; step <= 4; step++) {
      copy.style.setProperty('--display', (44 - 2 * step) + 'pt');
      copy.style.setProperty('--description', (12 - 0.5 * step) + 'pt');
      copy.style.setProperty('--body', (11 - 0.5 * step) + 'pt');
      failures = [];
      for (const el of copy.querySelectorAll('.title,.metadata,.symbol,.origin,.description,li,.notes')) {
        const rect = el.getBoundingClientRect();
        if (rect.right > frame.right + margins || rect.left < frame.left - margins ||
            rect.bottom > frame.bottom + margins || rect.top < frame.top - margins) {
          failures.push(el.closest('ul')?.className || el.className);
        }
      }
      if (!failures.length) {
        const photo = card.querySelector('.photo img').getBoundingClientRect();
        results.push({recipe_id: card.dataset.recipe, body_pt: 11 - .5 * step,
                      photo_mm: [photo.width, photo.height].map(px => Math.round(px * 25.4 / 96 * 100) / 100)});
        break;
      }
    }
    if (failures.length) throw Error('Print overflow for ' + card.dataset.recipe + ' in ' + [...new Set(failures)].join(', ') + ' at the 9 pt minimum');
  }
  return results;
}
