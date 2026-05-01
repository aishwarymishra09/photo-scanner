const eventNameInput = document.getElementById("event-name");
const eventIdInput = document.getElementById("event-id");
const eventCodeInput = document.getElementById("event-code");
const createEventButton = document.getElementById("create-event");
const loadEventButton = document.getElementById("load-event");
const eventCreatedText = document.getElementById("event-created");
const eventStatusText = document.getElementById("event-status");
const eventPhotoInput = document.getElementById("event-photo");
const uploadEventPhotoButton = document.getElementById("upload-event-photo");
const indexProgressText = document.getElementById("index-progress");
const eventGalleryGrid = document.getElementById("event-gallery-grid");
const refreshEventGalleryButton = document.getElementById("refresh-event-gallery");
const eventGalleryPrevButton = document.getElementById("event-gallery-prev");
const eventGalleryNextButton = document.getElementById("event-gallery-next");
const eventGalleryPageText = document.getElementById("event-gallery-page");

let currentEventId = null;
let currentEventCode = null;
let currentEventPage = 1;
const eventGalleryPageSize = 60;
let indexPollHandle = null;

const setDisabled = (disabled) => {
  createEventButton.disabled = disabled;
  loadEventButton.disabled = disabled;
  uploadEventPhotoButton.disabled = disabled;
  refreshEventGalleryButton.disabled = disabled;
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

const updateGalleryPager = (data) => {
  const page = data.page || 1;
  const totalPages = data.total_pages || 1;
  const total = data.total || 0;
  eventGalleryPageText.textContent = `Page ${page}/${totalPages} (${total} photos)`;
  eventGalleryPrevButton.disabled = !data.has_prev;
  eventGalleryNextButton.disabled = !data.has_next;
};

const renderIndexStatus = (status) => {
  const total = status.total_files || 0;
  const processed = status.processed_files || 0;
  if (status.state === "running") {
    indexProgressText.textContent = `Indexing in progress: ${processed}/${total} files`;
    return;
  }
  if (status.state === "queued") {
    indexProgressText.textContent = "Indexing queued...";
    return;
  }
  if (status.state === "ready") {
    indexProgressText.textContent = `Index ready: ${status.indexed_files || 0} files indexed`;
    return;
  }
  if (status.state === "failed") {
    indexProgressText.textContent = `Index failed: ${status.error || "Unknown error"}`;
    return;
  }
  indexProgressText.textContent = "";
};

const stopIndexPolling = () => {
  if (indexPollHandle) {
    clearInterval(indexPollHandle);
    indexPollHandle = null;
  }
};

const fetchIndexStatus = async () => {
  if (!currentEventId || !currentEventCode) {
    return;
  }
  const response = await fetch(
    `/events/${currentEventId}/index-status?code=${encodeURIComponent(currentEventCode)}`
  );
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Failed to fetch index status.");
  }
  renderIndexStatus(data);
  if (data.state !== "running" && data.state !== "queued") {
    stopIndexPolling();
  }
};

const startIndexPolling = () => {
  stopIndexPolling();
  fetchIndexStatus().catch((error) => {
    indexProgressText.textContent = error.message;
  });
  indexPollHandle = setInterval(() => {
    fetchIndexStatus().catch((error) => {
      indexProgressText.textContent = error.message;
      stopIndexPolling();
    });
  }, 2000);
};

const loadEventGallery = async (page = currentEventPage) => {
  if (!currentEventId || !currentEventCode) {
    eventGalleryGrid.innerHTML = "<p class=\"status\">Enter event ID and code.</p>";
    eventGalleryPageText.textContent = "Page 1";
    eventGalleryPrevButton.disabled = true;
    eventGalleryNextButton.disabled = true;
    return;
  }
  try {
    const response = await fetch(
      `/events/${currentEventId}/photos?code=${encodeURIComponent(currentEventCode)}&page=${page}&limit=${eventGalleryPageSize}`
    );
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Failed to load event gallery.");
    }
    currentEventPage = data.page || page;
    renderEventGallery(data.images || []);
    updateGalleryPager(data);
  } catch (error) {
    eventGalleryGrid.innerHTML = `<p class="status">${error.message}</p>`;
  }
};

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
    if (response.status === 403) {
      eventCreatedText.textContent = "Login required.";
      setDisabled(true);
      return;
    }
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Event creation failed.");
    }
    currentEventId = data.event_id;
    currentEventCode = data.code;
    currentEventPage = 1;
    eventIdInput.value = currentEventId;
    eventCodeInput.value = currentEventCode;
    eventCreatedText.textContent = `Link: ${data.link} | Code: ${data.code}`;
    eventStatusText.textContent = "Event loaded.";
    loadEventGallery();
    startIndexPolling();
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
    currentEventPage = 1;
    eventStatusText.textContent = "Event loaded.";
    loadEventGallery();
    startIndexPolling();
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
  const files = Array.from(eventPhotoInput.files || []);
  if (!files.length) {
    eventStatusText.textContent = "Select photos or a ZIP to upload.";
    return;
  }
  uploadEventPhotoButton.disabled = true;
  eventStatusText.textContent = "Uploading...";
  const formData = new FormData();
  files.forEach((file) => {
    formData.append("files", file);
  });
  try {
    const response = await fetch(`/events/${currentEventId}/photos/upload`, {
      method: "POST",
      body: formData,
    });
    if (response.status === 403) {
      eventStatusText.textContent = "Login required.";
      setDisabled(true);
      return;
    }
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Upload failed.");
    }
    if (data.saved_files && data.saved_files.length) {
      eventStatusText.textContent = `Added ${data.saved_files.length} file(s).`;
    } else {
      eventStatusText.textContent = "Upload complete.";
    }
    if (data.indexing) {
      renderIndexStatus(data.indexing);
    }
    startIndexPolling();
    eventPhotoInput.value = "";
    currentEventPage = 1;
    loadEventGallery(1);
  } catch (error) {
    eventStatusText.textContent = error.message;
  } finally {
    uploadEventPhotoButton.disabled = false;
  }
});

refreshEventGalleryButton.addEventListener("click", loadEventGallery);
eventGalleryPrevButton.addEventListener("click", () => {
  if (currentEventPage > 1) {
    loadEventGallery(currentEventPage - 1);
  }
});
eventGalleryNextButton.addEventListener("click", () => {
  loadEventGallery(currentEventPage + 1);
});
