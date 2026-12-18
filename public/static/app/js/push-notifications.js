function base64UrlToUint8Array(value) {
  const padding = "=".repeat((4 - (value.length % 4)) % 4);
  const base64 = (value + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = window.atob(base64);
  return Uint8Array.from(raw, (character) => character.charCodeAt(0));
}

async function initializePushNotifications() {
  const profileContainer = document.getElementById("push-notifications");
  const profileButton = document.getElementById("push-toggle");
  const profileStatus = document.getElementById("push-status");
  const overlayPushPrompt = document.getElementById("notification-push-prompt");
  const overlayPushButton = document.getElementById("notification-push-toggle");
  const overlayPushStatus = document.getElementById("notification-push-status");

  const config =
    profileContainer instanceof HTMLElement
      ? profileContainer
      : overlayPushPrompt;
  if (!(config instanceof HTMLElement)) return;
  const publicKey = config.dataset.vapidPublicKey || "";
  const csrfToken = config.dataset.csrf || "";
  const subscribeUrl = config.dataset.subscribeUrl || "";
  const unsubscribeUrl = config.dataset.unsubscribeUrl || "";
  const pushButtons = [profileButton, overlayPushButton].filter(
    (button) => button instanceof HTMLButtonElement,
  );
  const supported =
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window;

  let registration = null;
  let subscription = null;
  let busy = false;
  let initializationError = false;
  let feedback = "";
  const channel =
    "BroadcastChannel" in window
      ? new BroadcastChannel("student-hub-push")
      : null;

  const updateProfileStatus = (message) => {
    if (profileStatus instanceof HTMLElement) profileStatus.textContent = message;
  };

  const render = () => {
    const permission = supported ? window.Notification.permission : "unsupported";
    const configured = supported && Boolean(publicKey);
    const blocked = permission === "denied";
    const enabled =
      configured &&
      permission === "granted" &&
      Boolean(subscription);
    let status;

    if (!supported) {
      status = "This browser or connection does not support Web Push.";
    } else if (!publicKey) {
      status = "Push notifications are not configured on this server.";
    } else if (blocked) {
      status = "Allow notifications in your browser settings to enable them.";
    } else if (initializationError) {
      status = "Unable to initialize push notifications.";
    } else if (enabled) {
      status = "Notifications are enabled on this browser.";
    } else {
      status = "Notifications are disabled on this browser.";
    }

    if (overlayPushPrompt instanceof HTMLElement) {
      overlayPushPrompt.hidden =
        !configured || initializationError || enabled;
    }

    if (profileButton instanceof HTMLButtonElement) {
      profileButton.textContent = blocked
        ? "Notifications blocked"
        : !configured || initializationError
          ? "Notifications unavailable"
          : enabled
            ? "Disable Notifications"
            : "Enable Notifications";
      profileButton.disabled = busy || !configured || blocked || initializationError;
    }
    if (overlayPushButton instanceof HTMLButtonElement) {
      overlayPushButton.textContent = blocked
        ? "Notifications are blocked"
        : busy
          ? "Setting up…"
          : "Enable push notifications";
      overlayPushButton.disabled =
        busy || !configured || blocked || initializationError;
    }
    if (profileStatus instanceof HTMLElement) {
      updateProfileStatus(feedback || status);
    }
    if (overlayPushStatus instanceof HTMLElement) {
      overlayPushStatus.textContent = feedback || status;
    }
  };

  const getRegistration = async () => {
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    registration = await navigator.serviceWorker.ready;
    return registration;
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

  const refreshSubscription = async () => {
    if (!registration || busy) return;
    try {
      subscription = await registration.pushManager.getSubscription();
      initializationError = false;
      feedback = "";
      render();
    } catch (error) {
      initializationError = true;
      console.error("Unable to inspect push notification state.", error);
      render();
    }
  };

  const changeSubscription = async () => {
    if (!supported || !publicKey || window.Notification.permission === "denied") {
      render();
      return;
    }

    busy = true;
    feedback = "";
    render();
    let changed = false;
    try {
      if (subscription) {
        await postSubscription(unsubscribeUrl, { endpoint: subscription.endpoint });
        await subscription.unsubscribe();
        subscription = null;
        changed = true;
      } else {
        const permission =
          window.Notification.permission === "default"
            ? await window.Notification.requestPermission()
            : window.Notification.permission;
        if (permission !== "granted") {
          feedback = "Notifications were not enabled. You can try again at any time.";
          return;
        }

        const serviceWorker = await getRegistration();
        subscription = await serviceWorker.pushManager.getSubscription();
        if (!subscription) {
          subscription = await serviceWorker.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: base64UrlToUint8Array(publicKey),
          });
        }
        await postSubscription(subscribeUrl, subscription.toJSON());
        changed = true;
      }
    } catch (error) {
      console.error("Unable to update push notification settings.", error);
      feedback = "Unable to update notifications. Please try again.";
    } finally {
      busy = false;
      render();
      if (changed) channel?.postMessage("refresh");
    }
  };

  pushButtons.forEach((button) => {
    button.addEventListener("click", changeSubscription);
  });

  render();
  if (!supported || !publicKey || window.Notification.permission === "denied") return;

  try {
    await getRegistration();
    subscription = await registration.pushManager.getSubscription();
    render();
  } catch (error) {
    initializationError = true;
    console.error("Unable to inspect push notification state.", error);
    render();
    return;
  }

  window.addEventListener("focus", refreshSubscription);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshSubscription();
  });

  if (channel) {
    channel.addEventListener("message", refreshSubscription);
  }
}

document.addEventListener("DOMContentLoaded", initializePushNotifications);
