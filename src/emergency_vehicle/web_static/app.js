const CLASS_NAMES = ["Ambulance", "Dutch police", "Fire brigade", "Regular vehicle"];
const COLORS = ["#e23b36", "#2976e8", "#f0a52b", "#37a66a"];
const canvas = document.getElementById("canvas");
const context = canvas.getContext("2d");
const image = new Image();
const splitPicker = document.getElementById("split");
const imagePicker = document.getElementById("image-list");
const classPicker = document.getElementById("class-picker");
const defaultClassPicker = document.getElementById("default-class");
const modelPicker = document.getElementById("model-picker");
const statusText = document.getElementById("status");
const emptyState = document.getElementById("empty-state");
const gallery = document.getElementById("gallery");

let images = [];
let galleryImages = [];
let selectedGalleryNames = new Set();
let currentIndex = -1;
let currentSplit = "train";
let annotationBoxes = [];
let testDetections = [];
let selectedBox = -1;
let mode = "annotate";
let dirty = false;
let drag = null;
let batchRunning = false;
let imageLoadSequence = 0;
let navigationPending = false;

function setStatus(message, kind = "") {
  statusText.textContent = message;
  statusText.className = kind;
}

async function requestJSON(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

function postJSON(url, payload) {
  return requestJSON(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

function currentName() {
  return currentIndex >= 0 ? images[currentIndex] : "";
}

function imageURL(name = currentName(), split = currentSplit) {
  return `/api/image?split=${encodeURIComponent(split)}&name=${encodeURIComponent(name)}&v=${Date.now()}`;
}

function pixelBox(box, targetCanvas = canvas) {
  return {
    left: (box.x - box.width / 2) * targetCanvas.width,
    top: (box.y - box.height / 2) * targetCanvas.height,
    right: (box.x + box.width / 2) * targetCanvas.width,
    bottom: (box.y + box.height / 2) * targetCanvas.height,
  };
}

function drawBoxes(boxes, testing = false) {
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!image.complete || !image.naturalWidth) return;
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  boxes.forEach((box, index) => {
    const rect = pixelBox(box);
    const classId = Number.isInteger(box.classId) ? box.classId : 3;
    const color = COLORS[classId] || COLORS[3];
    context.lineWidth = index === selectedBox && !testing ? 4 : 3;
    context.strokeStyle = color;
    context.fillStyle = `${color}24`;
    context.fillRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top);
    context.strokeRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top);
    const name = testing
      ? `${box.name} ${Number(box.confidence).toFixed(2)}`
      : CLASS_NAMES[classId];
    context.font = "bold 16px Segoe UI, Arial";
    const labelWidth = context.measureText(name).width + 12;
    context.fillStyle = color;
    context.fillRect(rect.left, Math.max(0, rect.top - 25), labelWidth, 24);
    context.fillStyle = "#fff";
    context.fillText(name, rect.left + 6, Math.max(17, rect.top - 8));
    if (index === selectedBox && !testing) {
      context.fillStyle = "#fff";
      context.fillRect(rect.right - 5, rect.bottom - 5, 10, 10);
      context.strokeStyle = color;
      context.strokeRect(rect.right - 5, rect.bottom - 5, 10, 10);
    }
  });
}

function redraw() {
  drawBoxes(mode === "test" ? testDetections : annotationBoxes, mode === "test");
}

function canvasPoint(event) {
  const rect = canvas.getBoundingClientRect();
  return {
    x: (event.clientX - rect.left) * canvas.width / rect.width,
    y: (event.clientY - rect.top) * canvas.height / rect.height,
  };
}

function boxAt(point) {
  for (let index = annotationBoxes.length - 1; index >= 0; index -= 1) {
    const rect = pixelBox(annotationBoxes[index]);
    if (point.x >= rect.left && point.x <= rect.right && point.y >= rect.top && point.y <= rect.bottom) {
      return index;
    }
  }
  return -1;
}

function normalizedBox(rect, classId) {
  const left = Math.max(0, Math.min(canvas.width, Math.min(rect.left, rect.right)));
  const right = Math.max(0, Math.min(canvas.width, Math.max(rect.left, rect.right)));
  const top = Math.max(0, Math.min(canvas.height, Math.min(rect.top, rect.bottom)));
  const bottom = Math.max(0, Math.min(canvas.height, Math.max(rect.top, rect.bottom)));
  return {
    classId,
    x: (left + right) / (2 * canvas.width),
    y: (top + bottom) / (2 * canvas.height),
    width: (right - left) / canvas.width,
    height: (bottom - top) / canvas.height,
  };
}

function setSelection(name, selected) {
  if (selected) selectedGalleryNames.add(name);
  else selectedGalleryNames.delete(name);
  const card = [...gallery.children].find((item) => item.dataset.name === name);
  if (card) card.classList.toggle("selected", selected);
  document.getElementById("approve-selected").disabled = selectedGalleryNames.size === 0;
}

function renderGallery() {
  gallery.replaceChildren();
  galleryImages.forEach((item) => {
    const card = document.createElement("article");
    card.className = "gallery-card";
    card.dataset.name = item.filename;
    card.classList.toggle("selected", selectedGalleryNames.has(item.filename));

    const header = document.createElement("div");
    header.className = "gallery-card-header";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = selectedGalleryNames.has(item.filename);
    checkbox.setAttribute("aria-label", `Select ${item.filename} for approval`);
    checkbox.addEventListener("change", () => setSelection(item.filename, checkbox.checked));
    const title = document.createElement("strong");
    title.textContent = item.filename;
    header.append(checkbox, title);

    const preview = document.createElement("div");
    preview.className = "gallery-preview";
    const previewImage = document.createElement("img");
    previewImage.src = imageURL(item.filename);
    previewImage.alt = `Preview of ${item.filename}`;
    previewImage.loading = "lazy";
    const overlays = document.createElement("div");
    overlays.className = "gallery-overlay-layer";
    item.boxes.forEach((box) => {
      const classId = Number.isInteger(box.classId) ? box.classId : 3;
      const color = COLORS[classId] || COLORS[3];
      const overlay = document.createElement("span");
      overlay.className = "box-overlay";
      overlay.style.left = `${(box.x - box.width / 2) * 100}%`;
      overlay.style.top = `${(box.y - box.height / 2) * 100}%`;
      overlay.style.width = `${box.width * 100}%`;
      overlay.style.height = `${box.height * 100}%`;
      overlay.style.borderColor = color;
      overlay.style.backgroundColor = `${color}19`;
      overlay.title = CLASS_NAMES[classId];
      const label = document.createElement("span");
      label.className = "box-overlay-label";
      label.style.backgroundColor = color;
      label.textContent = CLASS_NAMES[classId];
      overlay.append(label);
      overlays.append(overlay);
    });
    preview.append(previewImage, overlays);

    const details = document.createElement("div");
    details.className = "gallery-card-details";
    const state = document.createElement("span");
    state.className = item.noVehicleDetected ? "gallery-status no-detections" : "gallery-status";
    if (item.noVehicleDetected) {
      state.textContent = item.reviewed
        ? "No vehicle detected · approved"
        : "No vehicle detected — add manually";
    } else if (item.status === "invalid") {
      state.className = "gallery-status invalid";
      state.textContent = "Invalid saved annotation — repair needed";
    } else if (item.reviewed) {
      state.textContent = `Approved · ${item.boxes.length} box${item.boxes.length === 1 ? "" : "es"}`;
    } else if (item.draft) {
      state.textContent = `${item.boxes.length} draft box${item.boxes.length === 1 ? "" : "es"}`;
    } else {
      state.textContent = "Not processed";
    }
    details.append(state);

    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "edit-image";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => openImage(item.filename));
    details.append(edit);

    const classCounts = new Map();
    item.boxes.forEach((box) => classCounts.set(box.classId, (classCounts.get(box.classId) || 0) + 1));
    const chips = document.createElement("div");
    chips.className = "gallery-classes";
    classCounts.forEach((count, classId) => {
      const chip = document.createElement("span");
      chip.className = "class-chip";
      chip.textContent = `${CLASS_NAMES[classId] || CLASS_NAMES[3]} · ${count}`;
      chips.append(chip);
    });

    card.append(header, preview, details, chips);
    if (item.status === "invalid") {
      const warning = document.createElement("div");
      warning.className = "gallery-warning";
      warning.textContent = `${item.annotationError} The original file is preserved; redraw and save a draft to repair it.`;
      card.append(warning);
    } else if (item.hasExistingLabels && item.draft) {
      const warning = document.createElement("div");
      warning.className = "gallery-warning";
      warning.textContent = "Existing labels are preserved; approval needs the overwrite option.";
      card.append(warning);
    }
    gallery.append(card);
  });
  document.getElementById("approve-selected").disabled = selectedGalleryNames.size === 0;
}

function renderProgress(progress) {
  document.getElementById("progress-summary").textContent =
    `${progress.approvedImages} approved · ${progress.draftImages} draft · ` +
    `${progress.invalidImages} invalid · ${progress.unprocessedImages} not processed · ` +
    `${progress.noVehicleDetectedImages} with no detections ` +
    `(${progress.totalImages} images in this split)`;
  const container = document.getElementById("class-progress");
  container.replaceChildren();
  progress.classes.forEach((item) => {
    const card = document.createElement("div");
    card.className = "class-progress-card";
    const title = document.createElement("strong");
    title.textContent = CLASS_NAMES[item.classId];
    const counts = document.createElement("span");
    counts.textContent =
      `${item.approvedBoxes} approved · ${item.draftBoxes} draft boxes`;
    card.append(title, counts);
    container.append(card);
  });
}

async function refreshGallery() {
  const split = encodeURIComponent(currentSplit);
  const [galleryResult, progress] = await Promise.all([
    requestJSON(`/api/gallery?split=${split}`),
    requestJSON(`/api/progress?split=${split}`),
  ]);
  galleryImages = galleryResult.images;
  selectedGalleryNames = new Set(
    [...selectedGalleryNames].filter((name) => galleryImages.some((item) => item.filename === name)),
  );
  renderGallery();
  renderProgress(progress);
}

async function loadImages(keepName = "") {
  const data = await requestJSON(`/api/images?split=${encodeURIComponent(currentSplit)}`);
  images = data.images;
  imagePicker.replaceChildren(...images.map((name) => {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = name;
    return option;
  }));
  if (!images.length) {
    currentIndex = -1;
    imagePicker.disabled = true;
    canvas.width = 0;
    canvas.height = 0;
    annotationBoxes = [];
    emptyState.textContent = "No photos in this split yet.";
    emptyState.classList.remove("hidden");
    document.getElementById("image-count").textContent = "No image selected";
  } else {
    imagePicker.disabled = false;
    currentIndex = Math.max(0, images.indexOf(keepName));
    imagePicker.value = images[currentIndex];
    await loadCurrentImage();
  }
  await refreshGallery();
}

async function loadCurrentImage() {
  if (currentIndex < 0) return;
  const filename = currentName();
  const split = currentSplit;
  const sequence = ++imageLoadSequence;
  selectedBox = -1;
  classPicker.value = defaultClassPicker.value;
  testDetections = [];
  dirty = false;
  imagePicker.value = filename;
  const labels = await requestJSON(
    `/api/labels?split=${encodeURIComponent(split)}&name=${encodeURIComponent(filename)}`,
  );
  if (sequence !== imageLoadSequence || currentSplit !== split || currentName() !== filename) return;
  annotationBoxes = labels.boxes;
  image.onload = () => {
    if (sequence !== imageLoadSequence) return;
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    emptyState.classList.add("hidden");
    redraw();
  };
  image.onerror = () => {
    if (sequence !== imageLoadSequence) return;
    emptyState.textContent = "This photo could not be opened.";
    emptyState.classList.remove("hidden");
  };
  image.src = imageURL(filename, split);
  document.getElementById("image-count").textContent = `${currentIndex + 1} of ${images.length} · ${filename}`;
  if (labels.noVehicleDetected) {
    setStatus("No vehicle was detected. Draw a box manually if one is present.");
  } else if (labels.status === "invalid") {
    setStatus(`${labels.annotationError} The saved file is unchanged; draw a corrected draft.`, "error");
  } else if (labels.reviewed) {
    setStatus(`${annotationBoxes.length} reviewed boxes loaded.`, "success");
  } else if (labels.draft) {
    setStatus(`${annotationBoxes.length} draft boxes loaded. Review before approval.`);
  } else {
    setStatus("No labels saved yet.");
  }
}

async function saveDraft() {
  if (currentIndex < 0) return;
  const result = await postJSON("/api/save-draft", {
    split: currentSplit,
    name: currentName(),
    defaultClass: Number(defaultClassPicker.value),
    boxes: annotationBoxes,
  });
  dirty = false;
  setStatus(`Saved ${result.boxes.length} box${result.boxes.length === 1 ? "" : "es"} as a draft.`, "success");
  await refreshGallery();
}

async function approveNames(names) {
  const overwriteExisting = document.getElementById("overwrite-annotations").checked;
  const result = await postJSON("/api/approve", {
    split: currentSplit,
    names,
    overwriteExisting,
  });
  const summary = [
    `${result.approved.length} approved`,
    `${result.skippedExisting.length} preserved`,
    `${result.skippedNoDraft.length} without annotations`,
    `${result.skippedInvalid.length} invalid`,
    `${result.alreadyApproved.length} already approved`,
  ].join(" · ");
  setStatus(summary, result.skippedExisting.length || result.skippedInvalid.length ? "error" : "success");
  return result;
}

async function approveCurrent() {
  if (currentIndex < 0) return;
  if (dirty) await saveDraft();
  const result = await approveNames([currentName()]);
  if (result.approved.includes(currentName())) {
    await loadCurrentImage();
  } else if (result.skippedExisting.includes(currentName())) {
    setStatus("Existing labels were preserved. Enable overwrite only if you intend to replace them.", "error");
  } else if (result.skippedNoDraft.includes(currentName())) {
    setStatus("Add or suggest boxes and save a draft before approving.", "error");
  } else if (result.skippedInvalid.includes(currentName())) {
    setStatus("The existing label is invalid. Correct it in the editor and explicitly overwrite to repair it.", "error");
  }
  await refreshGallery();
}

async function handleUnsavedChanges() {
  if (!dirty) return;
  if (window.confirm("Save these edits as a draft? Click Cancel to discard them.")) {
    await saveDraft();
  } else {
    dirty = false;
  }
}

async function suggestCurrentImage() {
  if (currentIndex < 0) return;
  if (dirty) await handleUnsavedChanges();
  setStatus("YOLO11 is finding vehicle boxes…");
  try {
    const result = await postJSON("/api/auto-label", {
      split: currentSplit,
      name: currentName(),
      classId: Number(defaultClassPicker.value),
      replaceDrafts: document.getElementById("replace-drafts").checked,
    });
    annotationBoxes = result.boxes;
    dirty = false;
    selectedBox = -1;
    redraw();
    setStatus(
      result.skipped
        ? "Kept the existing draft. Check Replace existing drafts to generate it again."
        : result.noVehicleDetected
          ? "No vehicle detected. This image is saved as a draft; add a box manually if needed."
          : `${result.boxes.length} vehicle box${result.boxes.length === 1 ? "" : "es"} saved as a draft.`,
      result.skipped || result.noVehicleDetected ? "" : "success",
    );
    await refreshGallery();
  } catch (error) {
    setStatus(error.message, "error");
  }
}

async function suggestFolder() {
  if (batchRunning || !images.length) return;
  try {
    if (dirty) await handleUnsavedChanges();
  } catch (error) {
    setStatus(error.message, "error");
    return;
  }
  batchRunning = true;
  const classId = Number(defaultClassPicker.value);
  const replaceDrafts = document.getElementById("replace-drafts").checked;
  const batchButton = document.getElementById("auto-label-folder");
  const singleButton = document.getElementById("auto-label");
  batchButton.disabled = true;
  singleButton.disabled = true;
  splitPicker.disabled = true;
  imagePicker.disabled = true;

  let generated = 0;
  let skipped = 0;
  let empty = 0;
  const failures = [];
  try {
    for (let index = 0; index < images.length; index += 1) {
      const name = images[index];
      setStatus(`Suggesting boxes for ${index + 1} of ${images.length}: ${name}`);
      try {
        const result = await postJSON("/api/auto-label", {
          split: currentSplit,
          name,
          classId,
          replaceDrafts,
        });
        if (result.skipped) skipped += 1;
        else {
          generated += 1;
          if (result.noVehicleDetected) empty += 1;
        }
      } catch (error) {
        failures.push(`${name}: ${error.message}`);
      }
    }
    await refreshGallery();
    const failureText = failures.length ? ` · ${failures.length} failed: ${failures.slice(0, 3).join("; ")}` : "";
    setStatus(
      `Folder suggestions finished: ${generated} created · ${skipped} existing drafts kept · ` +
      `${empty} with no detections${failureText}`,
      failures.length ? "error" : "success",
    );
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    batchRunning = false;
    batchButton.disabled = false;
    singleButton.disabled = false;
    splitPicker.disabled = false;
    imagePicker.disabled = images.length === 0;
  }
}

async function testModel() {
  setStatus("Running detection…");
  try {
    const result = await postJSON("/api/test", {
      split: currentSplit,
      name: currentName(),
      model: modelPicker.value,
    });
    testDetections = result.detections;
    redraw();
    setStatus(`${testDetections.length} detections returned.`, "success");
  } catch (error) {
    setStatus(error.message, "error");
  }
}

function setMode(nextMode) {
  mode = nextMode;
  document.getElementById("annotate-tab").classList.toggle("active", mode === "annotate");
  document.getElementById("test-tab").classList.toggle("active", mode === "test");
  document.querySelectorAll(".annotate-controls").forEach((element) => {
    element.classList.toggle("hidden", mode !== "annotate");
  });
  document.getElementById("test-controls").classList.toggle("hidden", mode !== "test");
  selectedBox = -1;
  redraw();
}

async function openImage(name) {
  try {
    await handleUnsavedChanges();
    const nextIndex = images.indexOf(name);
    if (nextIndex < 0) return;
    currentIndex = nextIndex;
    await loadCurrentImage();
    document.querySelector(".workspace").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    setStatus(error.message, "error");
  }
}

async function navigateImage(delta) {
  if (navigationPending) return;
  const nextIndex = currentIndex + delta;
  if (nextIndex < 0 || nextIndex >= images.length) return;
  if (!dirty) {
    currentIndex = nextIndex;
    loadCurrentImage().catch((error) => setStatus(error.message, "error"));
    return;
  }
  navigationPending = true;
  try {
    await handleUnsavedChanges();
    currentIndex = nextIndex;
    await loadCurrentImage();
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    navigationPending = false;
  }
}

async function skipImage() {
  if (currentIndex < 0 || currentIndex >= images.length - 1) {
    setStatus("There are no more images to skip to.");
    return;
  }
  if (dirty && !window.confirm("Discard unsaved edits and skip this image?")) return;
  dirty = false;
  currentIndex += 1;
  await loadCurrentImage();
}

canvas.addEventListener("pointerdown", (event) => {
  if (mode !== "annotate" || currentIndex < 0) return;
  const point = canvasPoint(event);
  const hit = boxAt(point);
  if (hit >= 0) {
    selectedBox = hit;
    const rect = pixelBox(annotationBoxes[hit]);
    const resizing = Math.abs(point.x - rect.right) < 14 && Math.abs(point.y - rect.bottom) < 14;
    drag = { type: resizing ? "resize" : "move", index: hit, start: point, original: { ...annotationBoxes[hit] } };
    classPicker.value = String(annotationBoxes[hit].classId);
  } else {
    selectedBox = -1;
    drag = { type: "draw", start: point };
  }
  canvas.setPointerCapture(event.pointerId);
  redraw();
});

canvas.addEventListener("pointermove", (event) => {
  if (!drag) return;
  const point = canvasPoint(event);
  if (drag.type === "draw") {
    redraw();
    const left = Math.min(drag.start.x, point.x);
    const top = Math.min(drag.start.y, point.y);
    context.strokeStyle = COLORS[Number(classPicker.value)];
    context.lineWidth = 2;
    context.strokeRect(left, top, Math.abs(point.x - drag.start.x), Math.abs(point.y - drag.start.y));
  } else if (drag.type === "move") {
    const dx = (point.x - drag.start.x) / canvas.width;
    const dy = (point.y - drag.start.y) / canvas.height;
    const original = drag.original;
    const box = annotationBoxes[drag.index];
    box.x = Math.max(original.width / 2, Math.min(1 - original.width / 2, original.x + dx));
    box.y = Math.max(original.height / 2, Math.min(1 - original.height / 2, original.y + dy));
    dirty = true;
    redraw();
  } else {
    const original = drag.original;
    const rect = pixelBox(original);
    rect.right = point.x;
    rect.bottom = point.y;
    const resized = normalizedBox(rect, original.classId);
    if (resized.width > 0 && resized.height > 0) {
      annotationBoxes[drag.index] = resized;
      dirty = true;
    }
    redraw();
  }
});

canvas.addEventListener("pointerup", (event) => {
  if (!drag) return;
  const point = canvasPoint(event);
  if (drag.type === "draw") {
    const created = normalizedBox(
      { left: drag.start.x, top: drag.start.y, right: point.x, bottom: point.y },
      Number(classPicker.value),
    );
    if (created.width * canvas.width >= 6 && created.height * canvas.height >= 6) {
      annotationBoxes.push(created);
      selectedBox = annotationBoxes.length - 1;
      dirty = true;
    }
  } else if (drag.type === "move") {
    annotationBoxes[drag.index].classId = Number(classPicker.value);
  }
  drag = null;
  redraw();
});

document.getElementById("auto-label").addEventListener("click", suggestCurrentImage);
document.getElementById("auto-label-folder").addEventListener("click", suggestFolder);
document.getElementById("test-image").addEventListener("click", testModel);
document.getElementById("save-draft").addEventListener("click", () => {
  saveDraft().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("approve-current").addEventListener("click", () => {
  approveCurrent().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("delete-box").addEventListener("click", () => {
  if (selectedBox < 0) return;
  annotationBoxes.splice(selectedBox, 1);
  selectedBox = -1;
  dirty = true;
  redraw();
});
document.getElementById("clear-selection").addEventListener("click", () => {
  selectedGalleryNames.clear();
  renderGallery();
});
document.getElementById("approve-selected").addEventListener("click", async () => {
  const names = [...selectedGalleryNames];
  if (!names.length) return;
  if (!window.confirm(`Approve annotations for ${names.length} selected image(s)?`)) return;
  try {
    if (dirty && names.includes(currentName())) await saveDraft();
    const result = await approveNames(names);
    const finished = new Set([...result.approved, ...result.alreadyApproved]);
    selectedGalleryNames = new Set(names.filter((name) => !finished.has(name)));
    await refreshGallery();
  } catch (error) {
    setStatus(error.message, "error");
  }
});

classPicker.addEventListener("change", () => {
  if (selectedBox < 0) return;
  annotationBoxes[selectedBox].classId = Number(classPicker.value);
  dirty = true;
  redraw();
});
defaultClassPicker.addEventListener("change", () => {
  if (selectedBox < 0) classPicker.value = defaultClassPicker.value;
});
imagePicker.addEventListener("change", () => {
  const nextIndex = images.indexOf(imagePicker.value);
  handleUnsavedChanges()
    .then(() => { currentIndex = nextIndex; return loadCurrentImage(); })
    .catch((error) => setStatus(error.message, "error"));
});
document.getElementById("previous").addEventListener("click", () => navigateImage(-1));
document.getElementById("next").addEventListener("click", () => navigateImage(1));
splitPicker.addEventListener("change", async () => {
  try {
    await handleUnsavedChanges();
    currentSplit = splitPicker.value;
    selectedGalleryNames.clear();
    await loadImages();
  } catch (error) {
    setStatus(error.message, "error");
  }
});
document.getElementById("annotate-tab").addEventListener("click", () => setMode("annotate"));
document.getElementById("test-tab").addEventListener("click", () => setMode("test"));

document.addEventListener("keydown", (event) => {
  const target = event.target;
  if (target instanceof HTMLElement && (
    target.isContentEditable || target instanceof HTMLInputElement || target instanceof HTMLSelectElement
  )) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && mode === "annotate") {
    event.preventDefault();
    saveDraft().catch((error) => setStatus(error.message, "error"));
    return;
  }
  if ((event.key === "Delete" || event.key === "Backspace") && mode === "annotate" && selectedBox >= 0) {
    annotationBoxes.splice(selectedBox, 1);
    selectedBox = -1;
    dirty = true;
    redraw();
  } else if (mode === "annotate" && !event.ctrlKey && !event.metaKey && event.key.toLowerCase() === "s") {
    event.preventDefault();
    skipImage().catch((error) => setStatus(error.message, "error"));
  } else if (mode === "annotate" && event.key === "ArrowLeft") {
    event.preventDefault();
    navigateImage(-1);
  } else if (mode === "annotate" && event.key === "ArrowRight") {
    event.preventDefault();
    navigateImage(1);
  }
});

async function initialize() {
  try {
    const status = await requestJSON("/api/status");
    document.getElementById("trained-option").disabled = !status.trainedModelAvailable;
    if (!status.trainedModelAvailable) {
      modelPicker.options[1].textContent = "Emergency-vehicle model (not trained yet)";
    }
    await loadImages();
  } catch (error) {
    emptyState.textContent = error.message;
    setStatus(error.message, "error");
  }
}

initialize();
