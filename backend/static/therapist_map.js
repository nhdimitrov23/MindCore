const mapButton = document.querySelector("#load-therapist-map");
const mapPanel = document.querySelector("#therapist-map");
const mapStatus = document.querySelector("#therapist-map-status");

function loadMapAsset(tag, attributes) {
  return new Promise((resolve, reject) => {
    const asset = Object.assign(document.createElement(tag), attributes);
    asset.addEventListener("load", resolve, { once: true });
    asset.addEventListener("error", reject, { once: true });
    document.head.append(asset);
  });
}

mapButton.hidden = false;
mapButton.addEventListener("click", async () => {
  mapButton.disabled = true;
  mapStatus.textContent = "Картата се зарежда…";
  try {
    const leafletURL = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/";
    await Promise.all([
      loadMapAsset("link", {
        rel: "stylesheet",
        href: leafletURL + "leaflet.css",
        integrity: "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=",
        crossOrigin: "anonymous",
      }),
      loadMapAsset("script", {
        src: leafletURL + "leaflet.js",
        integrity: "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=",
        crossOrigin: "anonymous",
      }),
    ]);

    mapPanel.hidden = false;
    const map = window.L.map(mapPanel, {
      scrollWheelZoom: false,
      zoomAnimation: false,
      fadeAnimation: false,
      markerZoomAnimation: false,
    }).setView([42.73, 25.48], 7);
    window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).on("tileerror", () => {
      mapStatus.textContent = "Част от картата не се зареди. Адресите са в списъка по-долу.";
    }).addTo(map);

    const pins = JSON.parse(document.querySelector("#therapist-pins").textContent);
    for (const pin of pins) {
      const popup = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = pin.name;
      const address = document.createElement("p");
      address.textContent = pin.address;
      const link = document.createElement("a");
      link.href = pin.url;
      link.textContent = "Свободни часове";
      popup.append(title, address, link);
      window.L.marker(pin.point, { alt: pin.name, title: pin.name }).addTo(map).bindPopup(popup);
    }
    if (pins.length === 1) {
      map.setView(pins[0].point, 13);
    } else if (pins.length > 1) {
      map.fitBounds(pins.map(pin => pin.point), { padding: [25, 25], maxZoom: 13 });
    }
    mapButton.hidden = true;
    mapPanel.focus();
    mapStatus.textContent = "";
  } catch {
    mapPanel.hidden = true;
    mapStatus.textContent = "Картата не се зареди. Можете да използвате списъка с адреси или да опитате отново.";
    mapButton.disabled = false;
  }
});
