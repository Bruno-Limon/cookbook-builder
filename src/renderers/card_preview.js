window.addEventListener("message", event => {
  if (event.source !== parent || event.data?.type !== "cookbook-card-calories" || typeof event.data.text !== "string") return;
  for (const root of [document, document.querySelector("#double-layout")?.content]) {
    const calories = root?.querySelector(".calories");
    if (calories) calories.textContent = event.data.text;
  }
});

async function previewCard(check, layout) {
  let height = layout === "double" ? 198 : 99;
  let areas, error;
  try {
    let failures = await check();
    if (failures.length && layout === "auto") {
      document.querySelector(".sheet").replaceWith(document.querySelector("#double-layout").content.cloneNode(true));
      height = 198;
      document.documentElement.style.setProperty("--sheet-height", height + "mm");
      failures = await check();
    }
    areas = failures.flatMap(item => item.areas);
  } catch {
    error = "The browser could not measure this card.";
  }
  const photo = document.querySelector(".photo");
  const image = photo?.querySelector("img");
  if (image) editCardPhoto(photo, image);
  const bounds = image ? photo.getBoundingClientRect() : null;
  const photoBox = bounds && {x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height};
  parent.postMessage({type: "cookbook-card-fit", height, areas, error, photoBox}, "*");
}

function editCardPhoto(photo, image) {
  const initial = image.getAttribute("src");
  let sourceKey, objectUrl;
  window.addEventListener("message", event => {
    if (event.source !== parent || event.data?.type !== "cookbook-card-photo") return;
    const {crop, file, key} = event.data;
    if (!crop) {
      if (objectUrl) {
        image.src = initial;
        photo.classList.remove("photo-editing");
        URL.revokeObjectURL(objectUrl);
        objectUrl = sourceKey = undefined;
      }
      return;
    }
    if (key !== sourceKey) {
      if (!(file instanceof Blob)) return;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = URL.createObjectURL(file);
      sourceKey = key;
      image.src = objectUrl;
    }
    const width = crop.right - crop.left;
    const height = crop.bottom - crop.top;
    photo.style.setProperty("--edit-width", `${100 / width}%`);
    photo.style.setProperty("--edit-height", `${100 / height}%`);
    photo.style.setProperty("--edit-left", `${-100 * crop.left / width}%`);
    photo.style.setProperty("--edit-top", `${-100 * crop.top / height}%`);
    photo.classList.add("photo-editing");
  });
}
