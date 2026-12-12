async () => {
  await document.fonts.ready;
  await Promise.all([...document.images].map(image => image.decode()));
  for (const image of document.querySelectorAll('.photo img')) {
    const { naturalWidth: width, naturalHeight: height } = image;
    if (width * 3 !== height * 2 && width * 33 !== height * 20) throw Error('Expected an optimized portrait');
  }
  const overflows = [];
  for (const card of document.querySelectorAll('.card')) {
    const copy = card.querySelector('.copy');
    const copyFrame = copy.getBoundingClientRect();
    const columnsFrame = card.querySelector('.columns').getBoundingClientRect();
    const items = card.querySelectorAll('.title,.metadata,.metadata span,.description,.group-title,li');
    const tolerance = 0.6;
    const failures = new Set();
    for (const el of items) {
      const frame = copy.contains(el) ? copyFrame : columnsFrame;
      const rect = el.getBoundingClientRect();
      if (rect.right > frame.right + tolerance || rect.left < frame.left - tolerance ||
          rect.bottom > frame.bottom + tolerance || rect.top < frame.top - tolerance) {
        failures.add(el.closest('ul, ol')?.className || el.className);
      }
    }
    if (failures.size) overflows.push({id: card.dataset.recipe, areas: [...failures]});
  }
  return overflows;
}
