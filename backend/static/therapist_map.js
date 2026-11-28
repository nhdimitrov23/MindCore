const mapButton = document.querySelector("#load-therapist-map");
const mapPanel = document.querySelector("#therapist-map");
const mapStatus = document.querySelector("#therapist-map-status");

mapButton.hidden = false;
mapButton.addEventListener("click", async () => {
  mapButton.disabled = true;
  mapStatus.textContent = "Картата се зарежда…";
  try {
    await loadLeaflet();
    mapPanel.hidden = false;
    const center = JSON.parse(document.querySelector("#therapist-map-center").textContent);
    const map = createStreetMap(mapPanel, {
      center: center ?? undefined,
      zoom: center ? 12 : undefined,
      onTileError: () => {
        mapStatus.textContent = "Част от картата не се зареди. Специалистите са в списъка по-долу.";
      },
    });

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
      if (pin.directions) {
        const directions = document.createElement("p");
        directions.textContent = pin.directions;
        popup.insertBefore(directions, link);
      }
      window.L.marker(pin.point, { alt: pin.name, title: pin.name }).addTo(map).bindPopup(popup);
    }
    if (!center && pins.length === 1) {
      map.setView(pins[0].point, 13);
    } else if (!center && pins.length > 1) {
      map.fitBounds(pins.map(pin => pin.point), { padding: [25, 25], maxZoom: 13 });
    }
    mapButton.hidden = true;
    mapPanel.focus();
    mapStatus.textContent = "";
  } catch {
    mapPanel.hidden = true;
    mapStatus.textContent = "Картата не се зареди. Можете да използвате списъка с специалисти или да опитате отново.";
    mapButton.disabled = false;
  }
});
