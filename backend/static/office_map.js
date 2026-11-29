const loadButton = document.querySelector("#load-office-map");
const clearButton = document.querySelector("#clear-office-pin");
const centerButton = document.querySelector("#select-office-center");
const mapActions = centerButton.parentElement;
const mapPanel = document.querySelector("#office-map");
const mapStatus = document.querySelector("#office-map-status");
const pinStatus = document.querySelector("#office-pin-status");
const address = document.querySelector("#office-address");
const delivery = document.querySelector("#profile-delivery");
const officeFields = document.querySelector("#office-fields");
const latitude = document.querySelector("#latitude");
const longitude = document.querySelector("#longitude");
let map;
let marker;

function syncOfficeFields() {
  const onlineOnly = delivery.value === "online";
  officeFields.hidden = onlineOnly;
  officeFields.disabled = onlineOnly;
  if (!onlineOnly) map?.invalidateSize();
}

delivery.addEventListener("change", syncOfficeFields);
syncOfficeFields();

function savedPoint() {
  const lat = latitude.value.trim().replace(",", ".");
  const lng = longitude.value.trim().replace(",", ".");
  if (!lat || !lng) return undefined;
  const point = [Number(lat), Number(lng)];
  return Math.abs(point[0]) <= 90 && Math.abs(point[1]) <= 180 ? point : undefined;
}

function showMarker(point) {
  if (marker) {
    marker.setLatLng(point);
  } else {
    marker = window.L.marker(point, {
      alt: "Избран кабинет",
      keyboard: false,
      interactive: false,
    }).addTo(map);
  }
}

function selectPoint(point) {
  const { lat, lng } = map.wrapLatLng(point);
  latitude.value = lat.toFixed(5);
  longitude.value = lng.toFixed(5);
  showMarker([Number(latitude.value), Number(longitude.value)]);
  address.required = true;
  clearButton.hidden = false;
  pinStatus.textContent = "Маркерът е избран. Изпратете профила за преглед.";
}

const initialPoint = savedPoint();
address.required = Boolean(initialPoint);
pinStatus.textContent = initialPoint ? "Профилът има избран маркер." : "Няма избран маркер.";
clearButton.hidden = !latitude.value && !longitude.value;
loadButton.hidden = false;

clearButton.addEventListener("click", () => {
  latitude.value = "";
  longitude.value = "";
  marker?.remove();
  marker = undefined;
  address.required = false;
  pinStatus.textContent = "Маркерът е премахнат. Изпратете профила за преглед.";
  (map ? mapPanel : loadButton).focus();
  clearButton.hidden = true;
});

centerButton.addEventListener("click", () => selectPoint(map.getCenter()));

loadButton.addEventListener("click", async () => {
  if (loadButton.getAttribute("aria-disabled") === "true") return;
  loadButton.setAttribute("aria-disabled", "true");
  mapStatus.textContent = "Картата се зарежда…";
  try {
    await loadLeaflet();
    const point = savedPoint();
    mapStatus.textContent = "";
    mapPanel.hidden = false;
    map = createStreetMap(mapPanel, {
      center: point ?? JSON.parse(mapPanel.dataset.mapCenter),
      zoom: point ? 16 : 12,
      onTileError: () => {
        mapStatus.textContent = "Част от картата не се зареди. Можете да запазите останалите промени в профила.";
      },
    });
    if (point) showMarker(point);
    map.on("click", ({ latlng }) => selectPoint(latlng));
    mapActions.hidden = false;
    mapPanel.focus();
    loadButton.hidden = true;
  } catch {
    map?.remove();
    map = undefined;
    marker = undefined;
    mapPanel.hidden = true;
    mapStatus.textContent = "Картата не се зареди. Опитайте отново или запазете останалите промени в профила.";
    loadButton.removeAttribute("aria-disabled");
  }
});
