function initializeProfilePage() {
  const file = document.getElementById("photo-file");
  const photoForm = document.getElementById("photo-form");
  const photoError = document.getElementById("photo-error");

  const openPhotoPicker = () => file?.click();
  document.getElementById("upload")?.addEventListener("click", openPhotoPicker);
  document.getElementById("photo-edit")?.addEventListener("click", openPhotoPicker);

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
    photoForm?.requestSubmit();
  });

  document.getElementById("remove")?.addEventListener("click", (event) => {
    if (!window.confirm("Remove your profile photo?")) event.preventDefault();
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

function base64UrlToUint8Array(value) {
  const padding = "=".repeat((4 - (value.length % 4)) % 4);
  const base64 = (value + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = window.atob(base64);
  return Uint8Array.from(raw, (character) => character.charCodeAt(0));
}

async function initializePushNotifications() {
  const container = document.getElementById("push-notifications");
  const button = document.getElementById("push-toggle");
  const status = document.getElementById("push-status");
  if (!(container instanceof HTMLElement) || !(button instanceof HTMLButtonElement) || !(status instanceof HTMLElement)) {
    return;
  }

  const publicKey = container.dataset.vapidPublicKey || "";
  const csrfToken = container.dataset.csrf || "";
  const subscribeUrl = container.dataset.subscribeUrl || "";
  const unsubscribeUrl = container.dataset.unsubscribeUrl || "";
  const supported =
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window;

  let subscription = null;

  const setStatus = (message, enabled = false) => {
    status.textContent = message;
    button.disabled = !enabled;
  };

  const getRegistration = async () => {
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    return navigator.serviceWorker.ready;
  };

  const updateButton = () => {
    if (window.Notification.permission === "denied") {
      button.textContent = "Notifications blocked";
      setStatus("Allow notifications in your browser settings to enable them.", false);
      return;
    }

    button.textContent = subscription ? "Disable Notifications" : "Enable Notifications";
    setStatus(
      subscription
        ? "Notifications are enabled on this browser."
        : "Notifications are disabled on this browser.",
      true,
    );
  };

  const postSubscription = async (url, payload) => {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      throw new Error(`Push subscription request failed (${response.status}).`);
    }
  };

  if (!supported) {
    button.textContent = "Notifications unavailable";
    setStatus("This browser or connection does not support Web Push.", false);
    return;
  }
  if (!publicKey) {
    button.textContent = "Notifications unavailable";
    setStatus("Push notifications are not configured on this server.", false);
    return;
  }

  try {
    const registration = await getRegistration();
    subscription = await registration.pushManager.getSubscription();
    updateButton();
  } catch (error) {
    console.error("Unable to inspect push notification state.", error);
    button.textContent = "Notifications unavailable";
    setStatus("Unable to initialize push notifications.", false);
    return;
  }

  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      if (subscription) {
        await postSubscription(unsubscribeUrl, { endpoint: subscription.endpoint });
        await subscription.unsubscribe();
        subscription = null;
        updateButton();
        return;
      }

      const permission = await window.Notification.requestPermission();
      if (permission !== "granted") {
        updateButton();
        return;
      }

      const registration = await getRegistration();
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: base64UrlToUint8Array(publicKey),
      });
      await postSubscription(subscribeUrl, subscription.toJSON());
      updateButton();
    } catch (error) {
      console.error("Unable to update push notification settings.", error);
      setStatus("Unable to update notifications. Please try again.", true);
    }
  });
}

document.addEventListener("DOMContentLoaded", initializeProfilePage);
document.addEventListener("DOMContentLoaded", initializePushNotifications);
