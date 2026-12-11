async function previewCard(check, layout) {
  let height = layout === "double" ? 198 : 99;
  try {
    let failures = await check();
    if (failures.length && layout === "auto") {
      document.querySelector(".sheet").replaceWith(document.querySelector("#double-layout").content.cloneNode(true));
      height = 198;
      document.documentElement.style.setProperty("--sheet-height", height + "mm");
      failures = await check();
    }
    parent.postMessage({type: "cookbook-card-fit", height, areas: failures.flatMap(item => item.areas)}, "*");
  } catch {
    parent.postMessage({type: "cookbook-card-fit", height, error: "The browser could not measure this card."}, "*");
  }
}
