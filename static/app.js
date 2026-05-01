const dropZone = document.getElementById("drop-zone");
const fileInput = document.getElementById("file-input");
const browseButton = document.getElementById("browse-button");
const searchButton = document.getElementById("search-button");
const addDbButton = document.getElementById("add-db-button");
const previewImage = document.getElementById("preview-image");
const statusText = document.getElementById("status");
const resultUpload = document.getElementById("result-upload");
const resultMatch = document.getElementById("result-match");
const confidenceText = document.getElementById("confidence");
const downloadLink = document.getElementById("download-link");
const galleryGrid = document.getElementById("gallery-grid");
const refreshGalleryButton = document.getElementById("refresh-gallery");
const eventNameInput = document.getElementById("event-name");
const eventIdInput = document.getElementById("event-id");
const eventCodeInput = document.getElementById("event-code");
const createEventButton = document.getElementById("create-event");
const loadEventButton = document.getElementById("load-event");
const eventCreatedText = document.getElementById("event-created");
const eventStatusText = document.getElementById("event-status");
const eventPhotoInput = document.getElementById("event-photo");
const uploadEventPhotoButton = document.getElementById("upload-event-photo");
const eventDropZone = document.getElementById("event-drop-zone");
const eventFileInput = document.getElementById("event-file-input");
const eventBrowseButton = document.getElementById("event-browse");
const eventPreviewImage = document.getElementById("event-preview");
const eventSearchButton = document.getElementById("event-search");
const eventThresholdInput = document.getElementById("event-threshold");
const eventMatchStatus = document.getElementById("event-match-status");
const eventUploadedImage = document.getElementById("event-uploaded");
const eventMatchedImage = document.getElementById("event-match");
const eventConfidence = document.getElementById("event-confidence");
const eventDownload = document.getElementById("event-download");
const eventMatchCount = document.getElementById("event-match-count");
const eventMatchGrid = document.getElementById("event-match-grid");
const eventSelectAllButton = document.getElementById("event-select-all");
const eventClearSelectionButton = document.getElementById("event-clear-selection");
const eventDownloadSelectedButton = document.getElementById("event-download-selected");
const eventGalleryGrid = document.getElementById("event-gallery-grid");
const refreshEventGalleryButton = document.getElementById("refresh-event-gallery");
const uploadPlaceholder = "/static/placeholder-upload.svg";
const matchPlaceholder = "/static/placeholder-match.svg";

let selectedFile = null;
let currentEventId = null;
let currentEventCode = null;
let eventSelfieFile = null;
let imageModal = null;

const showStatus = (message, isError = false) => {
  statusText.textContent = message;
  statusText.style.color = isError ? "#fca5a5" : "#cbd5f5";
};

const showEventStatus = (message, isError = false) => {
  eventMatchStatus.textContent = message;
  eventMatchStatus.style.color = isError ? "#fca5a5" : "#cbd5f5";
};

const clearResults = () => {
  resultUpload.src = uploadPlaceholder;
  resultMatch.src = matchPlaceholder;
  confidenceText.textContent = "";
  downloadLink.removeAttribute("href");
  downloadLink.classList.add("hidden");
};

const clearEventResults = () => {
  eventUploadedImage.src = uploadPlaceholder;
  eventMatchedImage.src = matchPlaceholder;
  eventConfidence.textContent = "";
  eventDownload.removeAttribute("href");
  eventDownload.classList.add("hidden");
  eventMatchCount.textContent = "";
  eventMatchGrid.innerHTML = "";
  eventDownloadSelectedButton.disabled = true;
};

const getSelectedMatchCheckboxes = () =>
  Array.from(eventMatchGrid.querySelectorAll(".match-select-checkbox:checked"));

const updateMatchSelectionStatus = () => {
  const selected = getSelectedMatchCheckboxes().length;
  eventDownloadSelectedButton.disabled = selected === 0;
  if (selected > 0) {
    eventMatchCount.textContent = `${selected} selected`;
  }
};

const ensureImageModal = () => {
  if (imageModal) {
    return imageModal;
  }

  const overlay = document.createElement("div");
  overlay.style.position = "fixed";
  overlay.style.inset = "0";
  overlay.style.background = "rgba(2, 6, 23, 0.9)";
  overlay.style.display = "none";
  overlay.style.alignItems = "center";
  overlay.style.justifyContent = "center";
  overlay.style.zIndex = "9999";
  overlay.style.padding = "24px";

  const container = document.createElement("div");
  container.style.maxWidth = "92vw";
  container.style.maxHeight = "92vh";
  container.style.display = "flex";
  container.style.flexDirection = "column";
  container.style.gap = "10px";
  container.style.alignItems = "flex-end";

  const closeButton = document.createElement("button");
  closeButton.type = "button";
  closeButton.textContent = "Close";
  closeButton.className = "button secondary";

  const image = document.createElement("img");
  image.alt = "Preview";
  image.style.maxWidth = "92vw";
  image.style.maxHeight = "84vh";
  image.style.borderRadius = "12px";
  image.style.boxShadow = "0 20px 40px rgba(0,0,0,0.45)";

  const close = () => {
    overlay.style.display = "none";
    image.removeAttribute("src");
  };

  closeButton.addEventListener("click", close);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) {
      close();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && overlay.style.display !== "none") {
      close();
    }
  });

  container.appendChild(closeButton);
  container.appendChild(image);
  overlay.appendChild(container);
  document.body.appendChild(overlay);
  imageModal = { overlay, image };
  return imageModal;
};

const openImageModal = (url) => {
  if (!url) {
    return;
  }
  const modal = ensureImageModal();
  modal.image.src = url;
  modal.overlay.style.display = "flex";
};

const renderMatchedPhotos = (matches) => {
  eventMatchGrid.innerHTML = "";
  if (!matches.length) {
    eventMatchCount.textContent = "No photos above threshold.";
    return;
  }

  eventMatchCount.textContent = `${matches.length} photo(s) above threshold`;
  matches.forEach((match) => {
    const card = document.createElement("div");
    card.className = "gallery-card";

    const img = document.createElement("img");
    img.src = match.match_image_url;
    img.alt = match.filename;
    img.style.cursor = "pointer";
    img.addEventListener("click", () => openImageModal(match.match_image_url));

    const score = document.createElement("p");
    score.className = "status";
    score.textContent = `Confidence: ${match.confidence}`;

    const selectLabel = document.createElement("label");
    selectLabel.className = "status";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "match-select-checkbox";
    checkbox.dataset.url = match.match_image_url;
    checkbox.addEventListener("change", updateMatchSelectionStatus);
    selectLabel.appendChild(checkbox);
    selectLabel.append(` Select ${match.filename}`);

    const download = document.createElement("a");
    download.href = match.match_image_url;
    download.download = "";
    download.className = "button secondary";
    download.textContent = "Download";

    card.appendChild(img);
    card.appendChild(score);
    card.appendChild(selectLabel);
    card.appendChild(download);
    eventMatchGrid.appendChild(card);
  });
  updateMatchSelectionStatus();
};

const renderGallery = (images) => {
  galleryGrid.innerHTML = "";
  if (!images.length) {
    galleryGrid.innerHTML = "<p class=\"status\">No images in database.</p>";
    return;
  }
  images.forEach((image) => {
    const card = document.createElement("div");
    card.className = "gallery-card";

    const img = document.createElement("img");
    img.src = image.url;
    img.alt = image.filename;
    img.style.cursor = "pointer";
    img.addEventListener("click", () => openImageModal(image.url));

    const download = document.createElement("a");
    download.href = image.url;
    download.download = "";
    download.className = "button secondary";
    download.textContent = "Download";

    card.appendChild(img);
    card.appendChild(download);
    galleryGrid.appendChild(card);
  });
};

const loadGallery = async () => {
  try {
    const response = await fetch("/database/list");
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Failed to load gallery.");
    }
    renderGallery(data.images || []);
  } catch (error) {
    galleryGrid.innerHTML = `<p class="status">${error.message}</p>`;
  }
};

const renderEventGallery = (images) => {
  eventGalleryGrid.innerHTML = "";
  if (!images.length) {
    eventGalleryGrid.innerHTML = "<p class=\"status\">No images in event.</p>";
    return;
  }
  images.forEach((image) => {
    const card = document.createElement("div");
    card.className = "gallery-card";

    const img = document.createElement("img");
    img.src = image.url;
    img.alt = image.filename;
    img.style.cursor = "pointer";
    img.addEventListener("click", () => openImageModal(image.url));

    const download = document.createElement("a");
    download.href = image.url;
    download.download = "";
    download.className = "button secondary";
    download.textContent = "Download";

    card.appendChild(img);
    card.appendChild(download);
    eventGalleryGrid.appendChild(card);
  });
};

const loadEventGallery = async () => {
  if (!currentEventId || !currentEventCode) {
    eventGalleryGrid.innerHTML = "<p class=\"status\">Enter event ID and code.</p>";
    return;
  }
  try {
    const response = await fetch(
      `/events/${currentEventId}/photos?code=${encodeURIComponent(currentEventCode)}`
    );
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Failed to load event gallery.");
    }
    renderEventGallery(data.images || []);
  } catch (error) {
    eventGalleryGrid.innerHTML = `<p class="status">${error.message}</p>`;
  }
};

const setPreview = (file) => {
  const reader = new FileReader();
  reader.onload = () => {
    previewImage.src = reader.result;
    previewImage.classList.remove("hidden");
  };
  reader.readAsDataURL(file);
};

const setEventPreview = (file) => {
  const reader = new FileReader();
  reader.onload = () => {
    eventPreviewImage.src = reader.result;
    eventPreviewImage.classList.remove("hidden");
  };
  reader.readAsDataURL(file);
};

const handleFile = (file) => {
  if (!file) {
    return;
  }
  if (!file.type.startsWith("image/")) {
    showStatus("Please select a valid image file.", true);
    return;
  }
  selectedFile = file;
  setPreview(file);
  searchButton.disabled = false;
  addDbButton.disabled = false;
  showStatus("Ready to search.");
  clearResults();
};

const handleEventFile = (file) => {
  if (!file) {
    return;
  }
  if (!file.type.startsWith("image/")) {
    showEventStatus("Please select a valid image file.", true);
    return;
  }
  eventSelfieFile = file;
  setEventPreview(file);
  eventSearchButton.disabled = false;
  showEventStatus("Ready to search.");
  clearEventResults();
};

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragover");
});

dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragover");
  const file = event.dataTransfer.files[0];
  handleFile(file);
});

browseButton.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (event) => handleFile(event.target.files[0]));

eventBrowseButton.addEventListener("click", () => eventFileInput.click());
eventFileInput.addEventListener("change", (event) => handleEventFile(event.target.files[0]));

searchButton.addEventListener("click", async () => {
  if (!selectedFile) {
    return;
  }

  searchButton.disabled = true;
  showStatus("Searching...");

  const formData = new FormData();
  formData.append("file", selectedFile);

  try {
    const response = await fetch("/upload", {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Upload failed.");
    }

    resultUpload.src = data.uploaded_image_url;
    resultMatch.src = data.match_image_url;
    confidenceText.textContent = `Confidence: ${data.confidence}`;
    downloadLink.href = data.match_image_url;
    downloadLink.classList.remove("hidden");
    showStatus(`Best match: ${data.best_match}`);
  } catch (error) {
    showStatus(error.message, true);
  } finally {
    searchButton.disabled = false;
  }
});

eventSearchButton.addEventListener("click", async () => {
  if (!eventSelfieFile || !currentEventId || !currentEventCode) {
    showEventStatus("Select a selfie and load an event.", true);
    return;
  }

  eventSearchButton.disabled = true;
  showEventStatus("Searching...");

  const formData = new FormData();
  formData.append("file", eventSelfieFile);
  formData.append("code", currentEventCode);
  formData.append("threshold", eventThresholdInput.value || "0.65");

  try {
    const response = await fetch(`/events/${currentEventId}/match`, {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Match failed.");
    }

    eventUploadedImage.src = data.uploaded_image_url;
    eventMatchedImage.src = data.match_image_url;
    eventMatchedImage.style.cursor = "pointer";
    eventMatchedImage.onclick = () => openImageModal(data.match_image_url);
    eventConfidence.textContent = `Confidence: ${data.confidence}`;
    eventDownload.href = data.match_image_url;
    eventDownload.classList.remove("hidden");
    renderMatchedPhotos(data.matches || []);
    showEventStatus(
      `Best match: ${data.best_match} | Matches: ${(data.matches || []).length} | Threshold: ${data.threshold}`
    );
  } catch (error) {
    showEventStatus(error.message, true);
  } finally {
    eventSearchButton.disabled = false;
  }
});

addDbButton.addEventListener("click", async () => {
  if (!selectedFile) {
    return;
  }

  addDbButton.disabled = true;
  showStatus("Adding to database...");

  const formData = new FormData();
  formData.append("file", selectedFile);

  try {
    const response = await fetch("/database/upload", {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Database upload failed.");
    }
    showStatus(`Added to database: ${data.filename}`);
    loadGallery();
  } catch (error) {
    showStatus(error.message, true);
  } finally {
    addDbButton.disabled = false;
  }
});

createEventButton.addEventListener("click", async () => {
  const name = eventNameInput.value.trim();
  if (!name) {
    eventCreatedText.textContent = "Enter an event name.";
    return;
  }
  createEventButton.disabled = true;
  eventCreatedText.textContent = "Creating...";
  try {
    const formData = new FormData();
    formData.append("name", name);
    const response = await fetch("/events", {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Event creation failed.");
    }
    currentEventId = data.event_id;
    currentEventCode = data.code;
    eventIdInput.value = currentEventId;
    eventCodeInput.value = currentEventCode;
    eventCreatedText.textContent = `Link: ${window.location.origin}${data.link} | Code: ${data.code}`;
    eventStatusText.textContent = "Event loaded.";
    loadEventGallery();
  } catch (error) {
    eventCreatedText.textContent = error.message;
  } finally {
    createEventButton.disabled = false;
  }
});

loadEventButton.addEventListener("click", async () => {
  const eventId = eventIdInput.value.trim();
  const code = eventCodeInput.value.trim();
  if (!eventId || !code) {
    eventStatusText.textContent = "Enter event ID and code.";
    return;
  }
  loadEventButton.disabled = true;
  eventStatusText.textContent = "Verifying...";
  try {
    const response = await fetch(`/events/${eventId}/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Login failed.");
    }
    currentEventId = eventId;
    currentEventCode = code;
    eventStatusText.textContent = "Event loaded.";
    loadEventGallery();
  } catch (error) {
    eventStatusText.textContent = error.message;
  } finally {
    loadEventButton.disabled = false;
  }
});

uploadEventPhotoButton.addEventListener("click", async () => {
  if (!currentEventId) {
    eventStatusText.textContent = "Load an event first.";
    return;
  }
  const file = eventPhotoInput.files[0];
  if (!file) {
    eventStatusText.textContent = "Select a photo to upload.";
    return;
  }
  uploadEventPhotoButton.disabled = true;
  eventStatusText.textContent = "Uploading...";
  const formData = new FormData();
  formData.append("file", file);
  try {
    const response = await fetch(`/events/${currentEventId}/photos/upload`, {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Upload failed.");
    }
    eventStatusText.textContent = `Added: ${data.filename}`;
    eventPhotoInput.value = "";
    loadEventGallery();
  } catch (error) {
    eventStatusText.textContent = error.message;
  } finally {
    uploadEventPhotoButton.disabled = false;
  }
});

refreshEventGalleryButton.addEventListener("click", loadEventGallery);
eventSelectAllButton.addEventListener("click", () => {
  eventMatchGrid.querySelectorAll(".match-select-checkbox").forEach((checkbox) => {
    checkbox.checked = true;
  });
  updateMatchSelectionStatus();
});
eventClearSelectionButton.addEventListener("click", () => {
  eventMatchGrid.querySelectorAll(".match-select-checkbox").forEach((checkbox) => {
    checkbox.checked = false;
  });
  updateMatchSelectionStatus();
});
eventDownloadSelectedButton.addEventListener("click", () => {
  const selected = getSelectedMatchCheckboxes();
  selected.forEach((checkbox) => {
    const url = checkbox.dataset.url;
    if (!url) {
      return;
    }
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  });
});

eventDropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  eventDropZone.classList.add("dragover");
});

eventDropZone.addEventListener("dragleave", () => {
  eventDropZone.classList.remove("dragover");
});

eventDropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  eventDropZone.classList.remove("dragover");
  const file = event.dataTransfer.files[0];
  handleEventFile(file);
});

refreshGalleryButton.addEventListener("click", loadGallery);

loadGallery();

const pathMatch = window.location.pathname.match(/^\/event\/([a-f0-9]+)/i);
if (pathMatch) {
  currentEventId = pathMatch[1];
  eventIdInput.value = currentEventId;
  eventStatusText.textContent = "Enter access code to load event.";
  loadEventGallery();
}
