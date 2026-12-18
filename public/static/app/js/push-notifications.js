function base64UrlToUint8Array(value) {
  const padding = "=".repeat((4 - (value.length % 4)) % 4);
  const base64 = (value + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = window.atob(base64);
  return Uint8Array.from(raw, (character) => character.charCodeAt(0));
}

async function initializePushNotifications() {
  const bell = document.getElementById("notification-bell");
  const profileContainer = document.getElementById("push-notifications");
  const profileButton = document.getElementById("push-toggle");
  const profileStatus = document.getElementById("push-status");
  if (!(bell instanceof HTMLButtonElement)) return;

  const config = profileContainer instanceof HTMLElement ? profileContainer : bell;
  const publicKey = config.dataset.vapidPublicKey || "";
  const csrfToken = config.dataset.csrf || "";
  const subscribeUrl = config.dataset.subscribeUrl || "";
  const unsubscribeUrl = config.dataset.unsubscribeUrl || "";
  const profileUrl = bell.dataset.profileUrl || "/profile/";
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
    const enabled = configured && !blocked && Boolean(subscription);
    let title;
    let status;

    if (!supported) {
      title = "Web Push notifications aren't supported in this browser";
      status = "This browser or connection does not support Web Push.";
    } else if (!publicKey) {
      title = "Push notifications aren't configured";
      status = "Push notifications are not configured on this server.";
    } else if (blocked) {
      title = "Notifications are blocked in your browser settings";
      status = "Allow notifications in your browser settings to enable them.";
    } else if (initializationError) {
      title = "Unable to initialize notifications";
      status = "Unable to initialize push notifications.";
    } else if (enabled) {
      title = "Notifications enabled — click to disable";
      status = "Notifications are enabled on this browser.";
    } else {
      title = "Enable notifications";
      status = "Notifications are disabled on this browser.";
    }

    bell.title = title;
    bell.setAttribute("aria-label", title);
    bell.setAttribute("aria-pressed", String(enabled));
    bell.classList.toggle("is-enabled", enabled);
    bell.disabled = busy;
    const indicator = bell.querySelector(".notification-bell-indicator");
    if (indicator instanceof HTMLElement) {
      indicator.hidden = !configured || blocked || initializationError || enabled;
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
    if (profileStatus instanceof HTMLElement) {
      updateProfileStatus(feedback || status);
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
      if (!(profileContainer instanceof HTMLElement)) {
        window.location.assign(profileUrl);
      }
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

  bell.addEventListener("click", changeSubscription);
  if (profileButton instanceof HTMLButtonElement) {
    profileButton.addEventListener("click", changeSubscription);
  }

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
