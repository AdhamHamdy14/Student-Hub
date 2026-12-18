function initializeProfilePage() {
  const file = document.getElementById("photo-file");
  const photoForm = document.getElementById("photo-form");
  const photoError = document.getElementById("photo-error");
  const cropModal = document.getElementById("photo-crop-modal");
  const cropCanvas = document.getElementById("photo-crop-canvas");
  const zoomInput = document.getElementById("photo-crop-zoom");
  const cancelCrop = document.getElementById("photo-crop-cancel");
  const saveCrop = document.getElementById("photo-crop-save");
  let cropImage = null;
  let cropOffset = { x: 0, y: 0 };
  let dragStart = null;

  const openPhotoPicker = () => file?.click();
  document.getElementById("upload")?.addEventListener("click", openPhotoPicker);
  document.getElementById("photo-edit")?.addEventListener("click", openPhotoPicker);

  const closeCrop = (clearInput = true) => {
    if (cropModal) cropModal.hidden = true;
    document.body.classList.remove("photo-crop-open");
    if (clearInput && file) file.value = "";
  };

  const clampOffset = () => {
    if (!cropImage || !cropCanvas) return;
    const size = cropCanvas.width;
    const zoom = Number(zoomInput?.value || 1);
    const base = Math.max(size / cropImage.naturalWidth, size / cropImage.naturalHeight);
    const scale = base * zoom;
    cropOffset.x = Math.max(
      -(cropImage.naturalWidth * scale - size) / 2,
      Math.min((cropImage.naturalWidth * scale - size) / 2, cropOffset.x),
    );
    cropOffset.y = Math.max(
      -(cropImage.naturalHeight * scale - size) / 2,
      Math.min((cropImage.naturalHeight * scale - size) / 2, cropOffset.y),
    );
  };

  const drawCrop = () => {
    if (!cropCanvas || !cropImage) return;
    const context = cropCanvas.getContext("2d");
    const size = cropCanvas.width;
    const zoom = Number(zoomInput?.value || 1);
    const base = Math.max(size / cropImage.naturalWidth, size / cropImage.naturalHeight);
    const scale = base * zoom;
    const width = cropImage.naturalWidth * scale;
    const height = cropImage.naturalHeight * scale;
    clampOffset();

    context.clearRect(0, 0, size, size);
    context.save();
    context.beginPath();
    context.arc(size / 2, size / 2, size / 2 - 3, 0, Math.PI * 2);
    context.clip();
    context.drawImage(cropImage, size / 2 - width / 2 + cropOffset.x, size / 2 - height / 2 + cropOffset.y, width, height);
    context.restore();

    context.save();
    context.beginPath();
    context.rect(0, 0, size, size);
    context.arc(size / 2, size / 2, size / 2 - 3, 0, Math.PI * 2, true);
    context.fillStyle = "rgba(17,24,39,.62)";
    context.fill("evenodd");
    context.restore();
  };

  file?.addEventListener("change", () => {
    const selectedFile = file.files?.[0];
    if (!selectedFile) return;
    if (!["image/png", "image/jpeg"].includes(selectedFile.type) || selectedFile.size > 2 * 1024 * 1024) {
      photoError.textContent = "Choose a JPG or PNG photo up to 2MB.";
      photoError.hidden = false;
      file.value = "";
      return;
    }

    photoError.hidden = true;
    const image = new Image();
    image.onload = () => {
      cropImage = image;
      cropOffset = { x: 0, y: 0 };
      if (zoomInput) zoomInput.value = "1";
      if (cropModal) cropModal.hidden = false;
      document.body.classList.add("photo-crop-open");
      drawCrop();
    };
    image.src = URL.createObjectURL(selectedFile);
  });

  zoomInput?.addEventListener("input", drawCrop);
  cancelCrop?.addEventListener("click", closeCrop);
  cropModal?.addEventListener("click", (event) => {
    if (event.target === cropModal) closeCrop();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && cropModal && !cropModal.hidden) closeCrop();
  });

  const pointerPosition = (event) => ({ x: event.clientX, y: event.clientY });
  cropCanvas?.addEventListener("pointerdown", (event) => {
    if (!cropImage) return;
    cropCanvas.setPointerCapture(event.pointerId);
    dragStart = { ...pointerPosition(event), offsetX: cropOffset.x, offsetY: cropOffset.y };
  });
  cropCanvas?.addEventListener("pointermove", (event) => {
    if (!dragStart) return;
    cropOffset.x = dragStart.offsetX + event.clientX - dragStart.x;
    cropOffset.y = dragStart.offsetY + event.clientY - dragStart.y;
    drawCrop();
  });
  cropCanvas?.addEventListener("pointerup", () => { dragStart = null; });
  cropCanvas?.addEventListener("pointercancel", () => { dragStart = null; });

  saveCrop?.addEventListener("click", () => {
    if (!cropImage || !cropCanvas || !file) return;
    const size = cropCanvas.width;
    const zoom = Number(zoomInput?.value || 1);
    const base = Math.max(size / cropImage.naturalWidth, size / cropImage.naturalHeight);
    const scale = base * zoom;
    clampOffset();
    const output = document.createElement("canvas");
    output.width = 512;
    output.height = 512;
    const sourceSize = size / scale;
    const sourceX = (cropImage.naturalWidth * scale - size) / 2 / scale - cropOffset.x / scale;
    const sourceY = (cropImage.naturalHeight * scale - size) / 2 / scale - cropOffset.y / scale;
    const context = output.getContext("2d");
    context.beginPath();
    context.arc(256, 256, 256, 0, Math.PI * 2);
    context.clip();
    context.drawImage(cropImage, sourceX, sourceY, sourceSize, sourceSize, 0, 0, 512, 512);

    output.toBlob((blob) => {
      if (!blob) return;
      const croppedFile = new File([blob], "profile-photo.png", { type: "image/png" });
      const transfer = new DataTransfer();
      transfer.items.add(croppedFile);
      file.files = transfer.files;
      closeCrop(false);
      photoForm?.requestSubmit();
    }, "image/png");
  });

  document.getElementById("focus-backup")?.addEventListener("click", () => {
    document.getElementById("backup-email")?.focus();
  });

  document.querySelectorAll(".toggle[data-target]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.target);
      if (!(input instanceof HTMLInputElement)) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      const label = button.getAttribute("aria-label") || "";
      button.setAttribute("aria-label", `${show ? "Hide" : "Show"}${label.replace(/^(Show|Hide)/, "")}`);
    });
  });

  document.querySelector(".security")?.addEventListener("submit", (event) => {
    const newPassword = document.getElementById("new");
    const confirmPassword = document.getElementById("confirm");
    if (!(newPassword instanceof HTMLInputElement) || !(confirmPassword instanceof HTMLInputElement)) return;

    newPassword.setCustomValidity(/[0-9\W_]/.test(newPassword.value) ? "" : "Include at least 1 number or symbol.");
    confirmPassword.setCustomValidity(
      newPassword.value === confirmPassword.value ? "" : "Passwords do not match.",
    );
    if (!newPassword.reportValidity() || !confirmPassword.reportValidity()) {
      event.preventDefault();
    }
  });
}

document.addEventListener("DOMContentLoaded", initializeProfilePage);
