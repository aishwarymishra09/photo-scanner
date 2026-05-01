const eventIdInput = document.getElementById("event-id");
const eventCodeInput = document.getElementById("event-code");
const loadEventButton = document.getElementById("load-event");
const eventStatusText = document.getElementById("event-status");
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
const eventGalleryGrid = document.getElementById("event-gallery-grid");
const refreshEventGalleryButton = document.getElementById("refresh-event-gallery");

let currentEventId = null;
let currentEventCode = null;
let eventSelfieFile = null;

const showEventStatus = (message, isError = false) => {
  eventMatchStatus.textContent = message;
  eventMatchStatus.style.color = isError ? "#fca5a5" : "#cbd5f5";
};

const clearEventResults = () => {
  eventUploadedImage.removeAttribute("src");
  eventMatchedImage.removeAttribute("src");
  eventConfidence.textContent = "";
  eventDownload.removeAttribute("href");
  eventDownload.classList.add("hidden");
  eventMatchCount.textContent = "";
  eventMatchGrid.innerHTML = "";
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

    const score = document.createElement("p");
    score.className = "status";
    score.textContent = `Confidence: ${match.confidence}`;

    const download = document.createElement("a");
    download.href = match.match_image_url;
    download.download = "";
    download.className = "button secondary";
    download.textContent = "Download";

    card.appendChild(img);
    card.appendChild(score);
    card.appendChild(download);
    eventMatchGrid.appendChild(card);
  });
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

const setEventPreview = (file) => {
  const reader = new FileReader();
  reader.onload = () => {
    eventPreviewImage.src = reader.result;
    eventPreviewImage.classList.remove("hidden");
  };
  reader.readAsDataURL(file);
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

eventBrowseButton.addEventListener("click", () => eventFileInput.click());
eventFileInput.addEventListener("change", (event) => handleEventFile(event.target.files[0]));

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

refreshEventGalleryButton.addEventListener("click", loadEventGallery);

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

const eventIdFromPage = document.body.dataset.eventId || "";
if (eventIdFromPage) {
  currentEventId = eventIdFromPage;
  eventIdInput.value = currentEventId;
  eventStatusText.textContent = "Enter access code to load event.";
}
