async function loadLeaflet() {
  const baseURL = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/";
  const assets = [
    Object.assign(document.createElement("link"), {
      rel: "stylesheet",
      href: baseURL + "leaflet.css",
      integrity: "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=",
      crossOrigin: "anonymous",
    }),
    Object.assign(document.createElement("script"), {
      src: baseURL + "leaflet.js",
      integrity: "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=",
      crossOrigin: "anonymous",
    }),
  ];
  try {
    await Promise.all(assets.map(asset => new Promise((resolve, reject) => {
      asset.addEventListener("load", resolve, { once: true });
      asset.addEventListener("error", reject, { once: true });
      document.head.append(asset);
    })));
  } catch (error) {
    for (const asset of assets) asset.remove();
    throw error;
  }
}

function createStreetMap(panel, { center = [42.73, 25.48], zoom = 7, onTileError }) {
  const map = window.L.map(panel, {
    scrollWheelZoom: false,
    zoomAnimation: false,
    fadeAnimation: false,
    markerZoomAnimation: false,
  }).setView(center, zoom);
  window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).on("tileerror", onTileError).addTo(map);
  return map;
}
