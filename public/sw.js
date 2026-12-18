const PUSH_NOTIFICATION_ICON = "/static/images/logo1-192.png";

self.addEventListener("push", (event) => {
  let payload = {
    title: "Student Hub",
    body: "You have a new notification.",
    url: "/",
  };

  if (event.data) {
    try {
      payload = { ...payload, ...event.data.json() };
    } catch (error) {
      console.error("Unable to parse push notification payload.", error);
    }
  }

  const notificationData = {
    url:
      typeof payload.url === "string" &&
      payload.url.startsWith("/") &&
      !payload.url.startsWith("//")
        ? payload.url
        : "/",
  };

  event.waitUntil(
    self.registration.showNotification(
      typeof payload.title === "string" ? payload.title : "Student Hub",
      {
        body:
          typeof payload.body === "string"
            ? payload.body
            : "You have a new notification.",
        icon: PUSH_NOTIFICATION_ICON,
        badge: PUSH_NOTIFICATION_ICON,
        data: notificationData,
      },
    ),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetUrl = new URL(
    event.notification.data?.url || "/",
    self.location.origin,
  ).href;

  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then((clients) => {
        const matchingClient = clients.find(
          (client) => new URL(client.url).origin === self.location.origin,
        );
        if (matchingClient) {
          return matchingClient.navigate(targetUrl).then((client) => {
            return client?.focus();
          });
        }
        return self.clients.openWindow(targetUrl);
      }),
  );
});
