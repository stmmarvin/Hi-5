const CLASS_NAMES = ["Ambulance", "Politie", "Brandweer", "Auto"];
const CLASS_TABS = [{ id: 3, name: "Auto" }, { id: 1, name: "Politie" }, { id: 0, name: "Ambulance" }, { id: 2, name: "Brandweer" }];
const COLORS = ["#e3b51b", "#2876d2", "#d83b36", "#7d8582"];
const MAX_IMPORT_BATCH_BYTES = 80 * 1024 * 1024;
const MAX_IMPORT_BATCH_FILES = 500;
const MAX_IMPORT_FILE_BYTES = 20 * 1024 * 1024;
const canvas = document.getElementById("canvas");
const context = canvas.getContext("2d");
const image = new Image();
const splitPicker = document.getElementById("split");
const imagePicker = document.getElementById("image-list");
const classPicker = document.getElementById("class-picker");
const defaultClassPicker = document.getElementById("default-class");
const modelPicker = document.getElementById("model-picker");
const testClassPicker = document.getElementById("test-class-picker");
const statusText = document.getElementById("status");
const emptyState = document.getElementById("empty-state");
const gallery = document.getElementById("gallery");

let images = [];
let galleryImages = [];
let selectedGalleryNames = new Set();
let currentIndex = -1;
let currentSplit = "train";
let currentClassId = 3;
let annotationBoxes = [];
let testDetections = [];
let testId = "";
let pendingFiles = [];
let importCheck = [];
let selectionVersion = 0;
let checkedSelectionVersion = -1;
let checkingImport = false;
let importingImages = false;
let selectedBox = -1;
let mode = "annotate";
let dirty = false;
let drag = null;
let batchRunning = false;
let imageLoadSequence = 0;
let navigationPending = false;
let latestTraining = {};
let evaluationJobId = "";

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
  if (mode === "test" && testId) return `/api/test-image?testId=${encodeURIComponent(testId)}&v=${Date.now()}`;
  return `/api/image?split=${encodeURIComponent(split)}&name=${encodeURIComponent(name)}&v=${Date.now()}`;
}

function activeBoxes() {
  return mode === "test" ? testDetections : annotationBoxes;
}

function activeClassId() {
  return Number(mode === "test" ? testClassPicker.value : classPicker.value);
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
    context.lineWidth = index === selectedBox ? 4 : 3;
    context.strokeStyle = color;
    context.fillStyle = `${color}24`;
    context.fillRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top);
    context.strokeRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top);
    const name = testing
      ? `${box.name || CLASS_NAMES[classId]}${Number.isFinite(Number(box.confidence)) ? ` ${Number(box.confidence).toFixed(2)}` : ""}`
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
  const boxes = activeBoxes();
  for (let index = boxes.length - 1; index >= 0; index -= 1) {
    const rect = pixelBox(boxes[index]);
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
    requestJSON(`/api/gallery?split=${split}&classId=${currentClassId}`),
    requestJSON(`/api/progress?split=${split}`),
  ]);
  galleryImages = galleryResult.images;
  selectedGalleryNames = new Set(
    [...selectedGalleryNames].filter((name) => galleryImages.some((item) => item.filename === name)),
  );
  renderGallery();
  renderProgress(progress);
}

function statCard(title, value) {
  const card = document.createElement("div");
  card.className = "stat-card";
  const label = document.createElement("span");
  label.textContent = title;
  const amount = document.createElement("strong");
  amount.textContent = String(value);
  card.append(label, amount);
  return card;
}

async function refreshStats() {
  const [stats, splits] = await Promise.all([
    requestJSON("/api/stats"),
    requestJSON("/api/splits"),
  ]);
  const overall = document.getElementById("overall-stats");
  overall.replaceChildren(
    statCard("Imported", stats.overall.totalImportedImages),
    statCard("Reviewed", stats.overall.manuallyReviewedImages),
    statCard("Ready for training", stats.overall.readyForTrainingImages),
    statCard("Train / val / test", `${stats.overall.trainingImages} / ${stats.overall.validationImages} / ${stats.overall.testingImages}`),
    statCard("Bounding boxes", stats.overall.totalBoundingBoxes),
    statCard("Completion", `${stats.overall.annotationCompletionPercent}%`),
  );
  const classes = document.getElementById("class-stats");
  classes.replaceChildren();
  stats.classes.forEach((item) => {
    const card = document.createElement("article");
    card.className = `class-stat class-${item.classId}`;
    const heading = document.createElement("strong");
    heading.textContent = CLASS_TABS.find((tab) => tab.id === item.classId).name;
    card.append(heading);
    card.append(
      statCard("Imported", item.totalImportedImages),
      statCard("Annotated / unannotated", `${item.annotatedImages} / ${item.unannotatedImages}`),
      statCard("Manually reviewed", item.manuallyReviewedImages),
      statCard("Ready for training", item.readyForTrainingImages),
      statCard("Train / val / test", `${item.trainingImages} / ${item.validationImages} / ${item.testingImages}`),
      statCard("Boxes", item.totalBoundingBoxes),
      statCard("Completion", `${item.annotationCompletionPercent}%`),
    );
    classes.append(card);
  });
  document.getElementById("train-ratio").value = Math.round(splits.ratios.train * 100);
  document.getElementById("val-ratio").value = Math.round(splits.ratios.val * 100);
  document.getElementById("test-ratio").value = Math.round(splits.ratios.test * 100);
}

function showUploadPreview() {
  const preview = document.getElementById("upload-preview");
  preview.querySelectorAll("img").forEach((item) => URL.revokeObjectURL(item.src));
  preview.replaceChildren();
  pendingFiles.forEach((file, index) => {
    const row = document.createElement("div");
    row.className = "upload-file";
    const thumbnail = document.createElement("img");
    thumbnail.src = URL.createObjectURL(file);
    thumbnail.alt = "";
    const name = document.createElement("span");
    name.textContent = file.webkitRelativePath || file.name;
    const result = importCheck[index];
    const state = document.createElement("span");
    state.className = result ? `upload-result ${result.status}` : "upload-result";
    state.textContent = result
      ? result.status === "duplicate"
        ? `Duplicate of ${result.duplicateOf}`
        : result.status === "error" ? result.error : result.status === "imported" ? "Imported" : "Ready"
      : "Not checked";
    row.append(thumbnail, name, state);
    preview.append(row);
  });
  if (checkedSelectionVersion === selectionVersion) {
    const ready = importCheck.filter((item) => item?.status === "ready").length;
    const duplicates = importCheck.filter((item) => item?.status === "duplicate").length;
    document.getElementById("upload-summary").textContent =
      `${ready} ready · ${duplicates} duplicate(s) · ${importCheck.length - ready - duplicates} invalid.`;
  } else {
    document.getElementById("upload-summary").textContent =
      pendingFiles.length ? `${pendingFiles.length} image(s) selected for ${CLASS_TABS.find((tab) => tab.id === currentClassId).name}.` : "No files selected.";
  }
}

function setPendingFiles(files) {
  if (importingImages) return;
  pendingFiles = [...files];
  selectionVersion += 1;
  importCheck = [];
  checkedSelectionVersion = -1;
  document.getElementById("image-upload").value = "";
  document.getElementById("folder-upload").value = "";
  showUploadPreview();
  updateImportButtons();
}

function updateImportButtons() {
  const busy = checkingImport || importingImages;
  document.getElementById("check-import").disabled = busy || pendingFiles.length === 0;
  document.getElementById("import-images").disabled = busy || pendingFiles.length === 0 ||
    (checkedSelectionVersion === selectionVersion && !importCheck.some((item) => item?.status === "ready"));
  document.getElementById("image-upload").disabled = importingImages;
  document.getElementById("folder-upload").disabled = importingImages;
  document.querySelectorAll(".class-tab").forEach((tab) => {
    tab.disabled = importingImages;
  });
}

function fileBatches(entries) {
  const batches = [];
  let batch = [];
  let batchBytes = 0;
  entries.forEach((entry) => {
    if (batch.length && (
      batch.length >= MAX_IMPORT_BATCH_FILES ||
      batchBytes + entry.file.size > MAX_IMPORT_BATCH_BYTES
    )) {
      batches.push(batch);
      batch = [];
      batchBytes = 0;
    }
    batch.push(entry);
    batchBytes += entry.file.size;
  });
  if (batch.length) batches.push(batch);
  return batches;
}

async function checkImport() {
  if (!pendingFiles.length || checkingImport || importingImages) return false;
  const files = [...pendingFiles];
  const version = selectionVersion;
  checkingImport = true;
  importCheck = new Array(files.length).fill(null);
  files.forEach((file, index) => {
    if (file.size > MAX_IMPORT_FILE_BYTES) {
      importCheck[index] = {
        filename: file.name,
        status: "error",
        error: "Image exceeds the 20 MiB per-image limit.",
      };
    }
  });
  showUploadPreview();
  updateImportButtons();
  let failedBatch = false;
  try {
    const entries = files
      .map((file, index) => ({ file, index }))
      .filter(({ file }) => file.size <= MAX_IMPORT_FILE_BYTES);
    for (const batch of fileBatches(entries)) {
      const form = new FormData();
      batch.forEach(({ file }) => form.append("files", file, file.webkitRelativePath || file.name));
      try {
        const result = await requestJSON("/api/import/check", { method: "POST", body: form });
        if (version !== selectionVersion) return false;
        if (!Array.isArray(result.results) || result.results.length !== batch.length) {
          throw new Error("The server returned an incomplete duplicate check.");
        }
        batch.forEach(({ index }, resultIndex) => {
          importCheck[index] = result.results[resultIndex];
        });
      } catch (error) {
        if (version !== selectionVersion) return false;
        failedBatch = true;
        batch.forEach(({ file, index }) => {
          importCheck[index] = {
            filename: file.name,
            status: "error",
            error: `Could not check image: ${error.message}`,
          };
        });
      }
      showUploadPreview();
    }
    if (version !== selectionVersion) return false;
    checkedSelectionVersion = version;
    const ready = importCheck.filter((item) => item?.status === "ready").length;
    const duplicates = importCheck.filter((item) => item?.status === "duplicate").length;
    const invalid = importCheck.length - ready - duplicates;
    document.getElementById("upload-summary").textContent =
      `${ready} ready · ${duplicates} duplicate(s) · ${invalid} invalid.`;
    if (failedBatch) setStatus("Some images could not be checked. See the upload list for details.", "error");
    updateImportButtons();
    return true;
  } finally {
    checkingImport = false;
    updateImportButtons();
  }
}

async function importReadyFiles() {
  if (checkingImport || importingImages || !pendingFiles.length) return;
  if (checkedSelectionVersion !== selectionVersion && !await checkImport()) return;
  const files = [...pendingFiles];
  const version = selectionVersion;
  const results = [...importCheck];
  const readyEntries = files
    .map((file, index) => ({ file, index }))
    .filter(({ index }) => results[index]?.status === "ready");
  if (!readyEntries.length) {
    setStatus("No checked images are ready to import. See the upload list.", "error");
    return;
  }
  const ratios = {
    train: Number(document.getElementById("train-ratio").value) / 100,
    val: Number(document.getElementById("val-ratio").value) / 100,
    test: Number(document.getElementById("test-ratio").value) / 100,
  };
  const classId = currentClassId;
  importingImages = true;
  updateImportButtons();
  try {
    for (const batch of fileBatches(readyEntries)) {
      const form = new FormData();
      form.append("classId", String(classId));
      form.append("ratios", JSON.stringify(ratios));
      batch.forEach(({ file }) => form.append("files", file, file.webkitRelativePath || file.name));
      try {
        const result = await requestJSON("/api/import", { method: "POST", body: form });
        if (version !== selectionVersion) return;
        if (!Array.isArray(result.results) || result.results.length !== batch.length) {
          throw new Error("The server returned an incomplete import result.");
        }
        batch.forEach(({ index }, resultIndex) => {
          results[index] = result.results[resultIndex];
        });
      } catch (error) {
        if (version !== selectionVersion) return;
        batch.forEach(({ file, index }) => {
          results[index] = {
            filename: file.name,
            status: "error",
            error: `Could not import image: ${error.message}`,
          };
        });
      }
    }
    if (version !== selectionVersion) return;
    const imported = results.filter((item) => item?.status === "imported").length;
    const duplicates = results.filter((item) => item?.status === "duplicate").length;
    const failed = results.filter((item) => item?.status === "error").length;
    const remaining = files
      .map((file, index) => ({ file, result: results[index] }))
      .filter(({ result }) => result?.status === "error");
    pendingFiles = remaining.map(({ file }) => file);
    importCheck = remaining.map(({ result }) => result);
    selectionVersion += 1;
    checkedSelectionVersion = selectionVersion;
    showUploadPreview();
    setStatus(
      `Imported ${imported}; skipped ${duplicates} duplicate(s); ${failed} failed. See the upload list for failures.`,
      failed ? "error" : "success",
    );
    await Promise.all([loadImages(), refreshStats()]);
  } finally {
    importingImages = false;
    updateImportButtons();
  }
}

async function loadImages(keepName = "") {
  const data = await requestJSON(`/api/images?split=${encodeURIComponent(currentSplit)}&classId=${currentClassId}`);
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
  await Promise.all([refreshGallery(), refreshStats()]);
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
  defaultClassPicker.value = String(labels.sourceClass);
  classPicker.value = defaultClassPicker.value;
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
  await Promise.all([refreshGallery(), refreshStats()]);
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
  await Promise.all([refreshGallery(), refreshStats()]);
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
    await Promise.all([refreshGallery(), refreshStats()]);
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
  if (!testId && currentIndex < 0) {
    setStatus("Upload a test image or select an image from the gallery.", "error");
    return;
  }
  setStatus("Running detection…");
  try {
    const option = modelPicker.options[modelPicker.selectedIndex];
    const result = await postJSON("/api/test", {
      ...(testId ? { testId } : { split: currentSplit, name: currentName() }),
      model: option.dataset.kind,
      checkpointId: modelPicker.value,
      confidence: Number(document.getElementById("confidence").value),
    });
    testDetections = result.detections;
    selectedBox = -1;
    redraw();
    document.getElementById("save-candidate").disabled = false;
    setStatus(`${testDetections.length} detections returned.`, "success");
  } catch (error) {
    setStatus(error.message, "error");
  }
}

async function uploadTestImage(file) {
  const form = new FormData();
  form.append("image", file, file.name);
  const result = await requestJSON("/api/test-upload", { method: "POST", body: form });
  testId = result.testId;
  testDetections = [];
  selectedBox = -1;
  testClassPicker.value = String(currentClassId);
  setMode("test");
  image.onload = () => {
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    emptyState.classList.add("hidden");
    redraw();
  };
  image.onerror = () => {
    emptyState.textContent = "The uploaded test image could not be opened.";
    emptyState.classList.remove("hidden");
  };
  image.src = `/api/test-image?testId=${encodeURIComponent(testId)}&v=${Date.now()}`;
  document.getElementById("image-count").textContent = `Test image · ${result.filename}`;
  document.getElementById("save-candidate").disabled = true;
  setStatus("Test image ready. Choose a checkpoint and run detection.");
}

async function compareModels() {
  const checkpointIds = [...document.getElementById("compare-checkpoints").selectedOptions].map((item) => item.value);
  if (!checkpointIds.length) {
    setStatus("Select at least one checkpoint to compare.", "error");
    return;
  }
  const result = await postJSON("/api/test-compare", {
    ...(testId ? { testId } : { split: currentSplit, name: currentName() }),
    checkpointIds,
    confidence: Number(document.getElementById("confidence").value),
  });
  const container = document.getElementById("evaluation-results");
  container.replaceChildren();
  result.results.forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${item.name}: ${item.detections.length} detection(s)`;
    button.addEventListener("click", () => {
      testDetections = item.detections;
      selectedBox = -1;
      redraw();
      document.getElementById("save-candidate").disabled = false;
      setStatus(`Showing ${item.name}. Correct the boxes and save as a candidate.`);
    });
    container.append(button);
  });
}

async function saveCandidate() {
  if (!testId) {
    setStatus("Upload a test image before saving a candidate.", "error");
    return;
  }
  const form = new FormData();
  form.append("testId", testId);
  form.append("classId", String(currentClassId));
  form.append("boxes", JSON.stringify(testDetections));
  const result = await requestJSON("/api/candidate", { method: "POST", body: form });
  setStatus(`Saved candidate ${result.candidateId}; it is not part of any dataset split.`, "success");
  await refreshCandidates();
}

async function refreshCandidates() {
  const { candidates } = await requestJSON("/api/candidates");
  const list = document.getElementById("candidate-list");
  list.replaceChildren();
  candidates.forEach((item) => {
    const row = document.createElement("div");
    row.className = "candidate-row";
    row.textContent = `${item.candidateId} · ${CLASS_TABS.find((tab) => tab.id === item.classId)?.name || "Unknown class"} · ${item.boxCount} box(es) · ${item.createdAt || ""}`;
    list.append(row);
  });
  if (!candidates.length) list.textContent = "No candidates saved yet.";
}

function addMetric(container, label, value) {
  const display = value === undefined || value === null || value === "" ? "—" :
    typeof value === "number" ? value.toFixed(3) : String(value);
  container.append(statCard(label, display));
}

function renderTraining(state) {
  latestTraining = state;
  const status = state.status || "idle";
  const current = Number(state.epoch || 0);
  const total = Number(state.epochs || 0);
  document.getElementById("training-state").textContent =
    `${status}${state.jobId ? ` · job ${state.jobId}` : ""}${total ? ` · epoch ${current}/${total}` : ""}` +
    `${state.remainingSeconds ? ` · about ${Math.ceil(state.remainingSeconds / 60)} min remaining` : ""}`;
  const progress = document.getElementById("training-progress");
  progress.value = total ? Math.min(1, current / total) : 0;
  const metrics = document.getElementById("training-metrics");
  metrics.replaceChildren();
  addMetric(metrics, "Train loss", state.trainLoss);
  addMetric(metrics, "Validation loss", state.validationLoss);
  addMetric(metrics, "Precision", state.precision);
  addMetric(metrics, "Recall", state.recall);
  addMetric(metrics, "mAP50", state.map50);
  addMetric(metrics, "mAP50–95", state.map50_95);
  document.getElementById("training-logs").textContent = state.logs || "";
  const active = ["starting", "running", "stopping"].includes(status);
  document.getElementById("start-training").disabled = active;
  document.getElementById("stop-training").disabled = !active;
  document.getElementById("resume-training").disabled = !(status === "stopped" && state.lastCheckpoint);
}

async function refreshTraining() {
  const previous = latestTraining.status;
  const state = await requestJSON("/api/training");
  renderTraining(state);
  if (state.status === "completed" && previous !== "completed") {
    await loadCheckpoints();
  }
}

function renderEvaluation(result) {
  const container = document.getElementById("evaluation-results");
  container.replaceChildren();
  if (!result || !result.perClass) return;
  const summary = document.createElement("p");
  summary.textContent = `Phase ${result.phase} · ${result.split} · precision ${Number(result.precision).toFixed(3)} · recall ${Number(result.recall).toFixed(3)} · mAP50 ${Number(result.map50).toFixed(3)} · mAP50–95 ${Number(result.map50_95).toFixed(3)}`;
  container.append(summary);
  const table = document.createElement("table");
  const header = document.createElement("tr");
  ["Class", "Precision", "Recall", "mAP50", "mAP50–95"].forEach((value) => {
    const cell = document.createElement("th");
    cell.textContent = value;
    header.append(cell);
  });
  table.append(header);
  Object.entries(result.perClass).forEach(([name, scores]) => {
    const row = document.createElement("tr");
    [name, scores.precision, scores.recall, scores.map50, scores.map50_95].forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = typeof value === "number" ? value.toFixed(3) : value ?? "n/a";
      row.append(cell);
    });
    table.append(row);
  });
  container.append(table);
  if (result.confusionMatrix) {
    const matrix = document.createElement("img");
    matrix.alt = "Evaluation confusion matrix";
    matrix.src = `/api/evaluation-image?path=${encodeURIComponent(result.confusionMatrix)}`;
    container.append(matrix);
  }
}

async function pollEvaluation() {
  while (evaluationJobId) {
    const state = await requestJSON(`/api/evaluation?jobId=${encodeURIComponent(evaluationJobId)}`);
    document.getElementById("evaluation-results").textContent =
      state.status === "running" || state.status === "starting" ? "Evaluation running…" :
        state.status === "failed" ? state.error || "Evaluation failed." : "";
    if (state.status === "completed") {
      renderEvaluation(state.result);
      evaluationJobId = "";
      return;
    }
    if (state.status === "failed") {
      evaluationJobId = "";
      return;
    }
    await new Promise((resolve) => window.setTimeout(resolve, 1200));
  }
}

function setMode(nextMode) {
  mode = nextMode;
  document.getElementById("annotate-tab").classList.toggle("active", mode === "annotate");
  document.getElementById("test-tab").classList.toggle("active", mode === "test");
  document.getElementById("training-tab").classList.toggle("active", mode === "training");
  document.getElementById("training-panel").classList.toggle("hidden", mode !== "training");
  document.getElementById("class-tabs").classList.toggle("hidden", mode !== "annotate");
  document.querySelectorAll(".workspace > .toolbar.annotate-controls").forEach((element) => {
    element.classList.toggle("hidden", mode !== "annotate");
  });
  document.querySelectorAll(".annotate-controls:not(.workspace > .toolbar)").forEach((element) => {
    element.classList.toggle("hidden", mode !== "annotate");
  });
  document.querySelector(".workspace").classList.toggle("hidden", mode === "training");
  document.querySelectorAll(".annotate-controls").forEach((element) => {
    if (!element.closest(".workspace")) element.classList.toggle("hidden", mode !== "annotate");
  });
  document.querySelectorAll(".test-controls").forEach((element) => {
    element.classList.toggle("hidden", mode !== "test");
  });
  selectedBox = -1;
  redraw();
  if (mode === "annotate" && currentIndex >= 0) {
    loadCurrentImage().catch((error) => setStatus(error.message, "error"));
  }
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

async function nextUnreviewed() {
  const pending = galleryImages.filter((item) => !item.reviewed);
  const next = pending.find((item) => images.indexOf(item.filename) > currentIndex) || pending[0];
  if (!next) {
    setStatus("Every image in this class and split is manually reviewed.", "success");
    return;
  }
  await openImage(next.filename);
}

canvas.addEventListener("pointerdown", (event) => {
  if (mode !== "annotate" && !(mode === "test" && testId)) return;
  if (mode === "annotate" && currentIndex < 0) return;
  const point = canvasPoint(event);
  const boxes = activeBoxes();
  const hit = boxAt(point);
  if (hit >= 0) {
    selectedBox = hit;
    const rect = pixelBox(boxes[hit]);
    const resizing = Math.abs(point.x - rect.right) < 14 && Math.abs(point.y - rect.bottom) < 14;
    drag = { type: resizing ? "resize" : "move", index: hit, start: point, original: { ...boxes[hit] } };
    (mode === "test" ? testClassPicker : classPicker).value = String(boxes[hit].classId);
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
  const boxes = activeBoxes();
  if (drag.type === "draw") {
    redraw();
    const left = Math.min(drag.start.x, point.x);
    const top = Math.min(drag.start.y, point.y);
    context.strokeStyle = COLORS[activeClassId()];
    context.lineWidth = 2;
    context.strokeRect(left, top, Math.abs(point.x - drag.start.x), Math.abs(point.y - drag.start.y));
  } else if (drag.type === "move") {
    const dx = (point.x - drag.start.x) / canvas.width;
    const dy = (point.y - drag.start.y) / canvas.height;
    const original = drag.original;
    const box = boxes[drag.index];
    box.x = Math.max(original.width / 2, Math.min(1 - original.width / 2, original.x + dx));
    box.y = Math.max(original.height / 2, Math.min(1 - original.height / 2, original.y + dy));
    if (mode === "annotate") dirty = true;
    redraw();
  } else {
    const original = drag.original;
    const rect = pixelBox(original);
    rect.right = point.x;
    rect.bottom = point.y;
    const resized = normalizedBox(rect, original.classId);
    if (resized.width > 0 && resized.height > 0) {
      boxes[drag.index] = mode === "test"
        ? { ...resized, name: CLASS_NAMES[resized.classId], confidence: original.confidence }
        : resized;
      if (mode === "annotate") dirty = true;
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
      activeClassId(),
    );
    if (created.width * canvas.width >= 6 && created.height * canvas.height >= 6) {
      const boxes = activeBoxes();
      boxes.push(mode === "test" ? { ...created, name: CLASS_NAMES[created.classId] } : created);
      selectedBox = boxes.length - 1;
      if (mode === "annotate") dirty = true;
    }
  } else if (drag.type === "move") {
    const boxes = activeBoxes();
    boxes[drag.index].classId = activeClassId();
    if (mode === "test") boxes[drag.index].name = CLASS_NAMES[boxes[drag.index].classId];
    else dirty = true;
  }
  drag = null;
  redraw();
});

document.getElementById("auto-label").addEventListener("click", suggestCurrentImage);
document.getElementById("auto-label-folder").addEventListener("click", suggestFolder);
document.getElementById("test-image").addEventListener("click", testModel);
document.getElementById("compare-models").addEventListener("click", () => {
  compareModels().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("save-candidate").addEventListener("click", () => {
  saveCandidate().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("delete-test-box").addEventListener("click", () => {
  if (selectedBox < 0 || !testId) return;
  testDetections.splice(selectedBox, 1);
  selectedBox = -1;
  redraw();
});
document.getElementById("test-upload").addEventListener("change", (event) => {
  const [file] = event.target.files;
  if (file) uploadTestImage(file).catch((error) => setStatus(error.message, "error"));
});
document.getElementById("image-upload").addEventListener("change", (event) => setPendingFiles(event.target.files));
document.getElementById("folder-upload").addEventListener("change", (event) => setPendingFiles(event.target.files));
document.getElementById("check-import").addEventListener("click", () => {
  checkImport().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("import-images").addEventListener("click", () => {
  importReadyFiles().catch((error) => setStatus(error.message, "error"));
});
const dropZone = document.getElementById("drop-zone");
dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("dragging");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragging"));
dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragging");
  if (!importingImages && event.dataTransfer.files.length) setPendingFiles(event.dataTransfer.files);
});
document.getElementById("save-ratios").addEventListener("click", async () => {
  const ratios = {
    train: Number(document.getElementById("train-ratio").value),
    val: Number(document.getElementById("val-ratio").value),
    test: Number(document.getElementById("test-ratio").value),
  };
  if (Object.values(ratios).some((value) => !Number.isFinite(value)) ||
      Object.values(ratios).reduce((sum, value) => sum + value, 0) !== 100) {
    setStatus("Train, validation, and test percentages must add up to 100.", "error");
    return;
  }
  try {
    await postJSON("/api/splits", { ratios: Object.fromEntries(
      Object.entries(ratios).map(([key, value]) => [key, value / 100]),
    ) });
    setStatus("Split ratios saved. Existing image assignments were preserved.", "success");
  } catch (error) {
    setStatus(error.message, "error");
  }
});
document.getElementById("start-training").addEventListener("click", async () => {
  try {
    const result = await postJSON("/api/training/start", {
      baseModel: document.getElementById("base-model").value,
      startingCheckpoint: document.getElementById("starting-checkpoint").value,
      phase: Number(document.getElementById("training-phase").value),
      epochs: Number(document.getElementById("epochs").value),
      batchSize: Number(document.getElementById("batch-size").value),
      imageSize: Number(document.getElementById("image-size").value),
      device: document.getElementById("training-device").value,
      patience: Number(document.getElementById("patience").value),
    });
    setStatus(`Training job ${result.jobId} started.`, "success");
    await refreshTraining();
  } catch (error) {
    setStatus(error.message, "error");
  }
});
document.getElementById("stop-training").addEventListener("click", async () => {
  try {
    await postJSON("/api/training/stop", { jobId: latestTraining.jobId });
    await refreshTraining();
  } catch (error) {
    setStatus(error.message, "error");
  }
});
document.getElementById("resume-training").addEventListener("click", async () => {
  try {
    const result = await postJSON("/api/training/resume", {
      jobId: latestTraining.jobId,
      baseModel: document.getElementById("base-model").value,
      startingCheckpoint: document.getElementById("starting-checkpoint").value,
      epochs: Number(document.getElementById("epochs").value),
      batchSize: Number(document.getElementById("batch-size").value),
      imageSize: Number(document.getElementById("image-size").value),
      device: document.getElementById("training-device").value,
      patience: Number(document.getElementById("patience").value),
    });
    setStatus(`Resume job ${result.jobId} started.`, "success");
    await refreshTraining();
  } catch (error) {
    setStatus(error.message, "error");
  }
});
document.getElementById("run-evaluation").addEventListener("click", async () => {
  try {
    const result = await postJSON("/api/evaluate", {
      checkpointId: document.getElementById("evaluation-checkpoint").value,
      phase: Number(document.getElementById("evaluation-phase").value),
      split: document.getElementById("evaluation-split").value,
      device: document.getElementById("evaluation-device").value,
    });
    evaluationJobId = result.jobId;
    await pollEvaluation();
  } catch (error) {
    document.getElementById("evaluation-results").textContent = error.message;
  }
});
document.getElementById("save-draft").addEventListener("click", () => {
  saveDraft().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("approve-current").addEventListener("click", () => {
  approveCurrent().catch((error) => setStatus(error.message, "error"));
});
document.getElementById("delete-box").addEventListener("click", () => {
  if (selectedBox < 0) return;
  activeBoxes().splice(selectedBox, 1);
  selectedBox = -1;
  if (mode === "annotate") dirty = true;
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
    await Promise.all([refreshGallery(), refreshStats()]);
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
testClassPicker.addEventListener("change", () => {
  if (selectedBox < 0 || !testDetections[selectedBox]) return;
  testDetections[selectedBox].classId = Number(testClassPicker.value);
  testDetections[selectedBox].name = CLASS_NAMES[testDetections[selectedBox].classId];
  redraw();
});
defaultClassPicker.addEventListener("change", () => {
  if (selectedBox < 0) classPicker.value = defaultClassPicker.value;
});
imagePicker.addEventListener("change", () => {
  const nextIndex = images.indexOf(imagePicker.value);
  testId = "";
  handleUnsavedChanges()
    .then(() => { currentIndex = nextIndex; return loadCurrentImage(); })
    .catch((error) => setStatus(error.message, "error"));
});
document.getElementById("previous").addEventListener("click", () => navigateImage(-1));
document.getElementById("next").addEventListener("click", () => navigateImage(1));
document.getElementById("next-unreviewed").addEventListener("click", () => {
  nextUnreviewed().catch((error) => setStatus(error.message, "error"));
});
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
document.getElementById("training-tab").addEventListener("click", () => setMode("training"));
document.querySelectorAll(".class-tab").forEach((button) => {
  button.addEventListener("click", async () => {
    if (importingImages) return;
    if (dirty) await handleUnsavedChanges();
    currentClassId = Number(button.dataset.classId);
    document.querySelectorAll(".class-tab").forEach((tab) => tab.classList.toggle("active", tab === button));
    defaultClassPicker.value = String(currentClassId);
    classPicker.value = String(currentClassId);
    document.getElementById("upload-class-name").textContent = button.textContent;
    selectedGalleryNames.clear();
    await loadImages();
  });
});
async function loadCheckpoints() {
  const { checkpoints } = await requestJSON("/api/checkpoints");
  const selects = [modelPicker, document.getElementById("starting-checkpoint"), document.getElementById("compare-checkpoints")];
  selects.forEach((select) => select.replaceChildren());
  const evaluationSelect = document.getElementById("evaluation-checkpoint");
  evaluationSelect.replaceChildren();
  checkpoints.forEach((checkpoint) => {
    [modelPicker, document.getElementById("starting-checkpoint"), document.getElementById("compare-checkpoints")].forEach((select) => {
      const option = document.createElement("option");
      option.value = checkpoint.id;
      option.textContent = checkpoint.name;
      option.dataset.kind = checkpoint.kind;
      select.append(option);
    });
    if (checkpoint.kind === "trained") {
      const option = document.createElement("option");
      option.value = checkpoint.id;
      option.textContent = checkpoint.name;
      if (checkpoint.phase) option.dataset.phase = String(checkpoint.phase);
      evaluationSelect.append(option);
    }
  });
  modelPicker.value = "base:yolo11n.pt";
  document.getElementById("starting-checkpoint").value = "base:yolo11n.pt";
  document.getElementById("compare-checkpoints").selectedIndex = -1;
}
modelPicker.addEventListener("change", () => {
  const selected = modelPicker.options[modelPicker.selectedIndex];
  if (selected && selected.value.startsWith("base:")) {
    document.getElementById("starting-checkpoint").value = selected.value;
    document.getElementById("base-model").value = selected.value.slice(5);
  }
});
document.getElementById("starting-checkpoint").addEventListener("change", () => {
  const selected = document.getElementById("starting-checkpoint");
  if (selected.value.startsWith("base:")) {
    document.getElementById("base-model").value = selected.value.slice(5);
  }
});
document.getElementById("base-model").addEventListener("change", (event) => {
  const starting = document.getElementById("starting-checkpoint");
  if (starting.value.startsWith("base:")) starting.value = `base:${event.target.value}`;
});
document.getElementById("evaluation-checkpoint").addEventListener("change", (event) => {
  const option = event.target.options[event.target.selectedIndex];
  if (option?.dataset.phase) document.getElementById("evaluation-phase").value = option.dataset.phase;
});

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
    await requestJSON("/api/status");
    await Promise.all([
      loadCheckpoints(),
      loadImages(),
      refreshStats(),
      refreshTraining(),
      refreshCandidates(),
    ]);
    window.setInterval(() => {
      refreshTraining().catch((error) => setStatus(error.message, "error"));
    }, 1500);
  } catch (error) {
    emptyState.textContent = error.message;
    setStatus(error.message, "error");
  }
}

initialize();
