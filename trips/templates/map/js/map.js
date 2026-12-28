// The map: our own outline first, the street map later, the same pins on both.

const WORLD = 10000; // the outline's units: Web Mercator, as in scripts/draw_outline.py
const mercator = ([lon, lat]) => [
  (lon + 180) / 360 * WORLD,
  (0.5 - Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360)) / (2 * Math.PI)) * WORLD,
];
const view = { scale: 1, x: 0, y: 0, stop: null };
let street = null; // the street map, once it is there
const pins = [];
const truck = { node: element("div") };
truck.node.id = "truck";

function project(place) {
  if (street) {
    const { x, y } = street.project(place);
    return [x, y];
  }
  const [x, y] = mercator(place);
  return [x * view.scale + view.x, y * view.scale + view.y];
}

function setPin(pin) {
  if (!pin.at) return;
  const [x, y] = project(pin.at);
  pin.node.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
}

function setPins() {
  const numbered = [];
  for (const pin of pins) {
    setPin(pin);
    const [x, y] = project(pin.at);
    const covers = numbered.some(([x2, y2]) => Math.hypot(x - x2, y - y2) < 27);
    pin.node.classList.toggle("small", covers);
    if (!covers) numbered.push([x, y]);
  }
  setPin(truck);
}

function bounds() {
  const line = drive ? drive.line : [[-124.5, 25], [-67, 49]];
  const box = [[Infinity, Infinity], [-Infinity, -Infinity]];
  for (const point of line) {
    for (const axis of [0, 1]) {
      box[0][axis] = Math.min(box[0][axis], point[axis]);
      box[1][axis] = Math.max(box[1][axis], point[axis]);
    }
  }
  return box;
}

const padding = () => (phone.matches ? 34 : 64);

function drawSketch() {
  const { clientWidth: width, clientHeight: height } = $("#map");
  const [[west, south], [east, north]] = bounds();
  const [x1, y1] = mercator([west, north]), [x2, y2] = mercator([east, south]);
  const room = 2 * padding();
  view.scale = Math.min((width - room) / (x2 - x1 || 1), (height - room) / (y2 - y1 || 1), 12);
  let middle = [(x1 + x2) / 2, (y1 + y2) / 2];
  if (view.stop) {
    view.scale = Math.max(view.scale * 5, 4);
    middle = mercator([view.stop.lon, view.stop.lat]);
  }
  view.x = width / 2 - middle[0] * view.scale;
  view.y = height / 2 - middle[1] * view.scale;
  $("#sketch g").setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.scale})`);
  const path = drive
    ? "M" + drive.line.map((place) => mercator(place).map((v) => v.toFixed(1)).join(" ")).join("L")
    : "";
  for (const node of document.querySelectorAll("#sketch .road")) node.setAttribute("d", path);
}

function showWhole(duration = 700) {
  view.stop = null;
  if (!street) { drawSketch(); setPins(); }
  street?.fitBounds(bounds(), { padding: padding(), maxZoom: 13, duration: calm.matches ? 0 : duration });
  $("#whole").hidden = true;
}

function drawStreet() {
  if (!street?.getStyle()) return;
  const css = getComputedStyle(document.documentElement);
  const data = drive ? drive.plan.map.features[0] : { type: "FeatureCollection", features: [] };
  if (dark.matches && !street.getSource("road")) lighten(street);
  const source = street.getSource("road");
  if (source) return source.setData(data);
  street.addSource("road", { type: "geojson", data });
  const layout = { "line-cap": "round", "line-join": "round" };
  const { layers } = street.getStyle();
  const label = layers[layers.findLastIndex((layer) => layer.type !== "symbol") + 1]?.id; // names stay on top
  for (const [id, color, width] of [["road-case", "--case", 9], ["road", "--go", 5]]) {
    const paint = { "line-color": css.getPropertyValue(color).trim(), "line-width": width };
    street.addLayer({ id, source: "road", type: "line", layout, paint }, label);
  }
}

/** The dark map of the server is nearly black. Land, water, roads and names get our own steps. */
function lighten(map) {
  for (const { id, type } of map.getStyle().layers) {
    const water = /water/.test(id);
    if (type === "background") map.setPaintProperty(id, "background-color", "#20272b");
    else if (type === "fill") map.setPaintProperty(id, "fill-color", water ? "#0f1315" : "#242c31");
    else if (type === "line") map.setPaintProperty(id, "line-color", water ? "#0f1315" : "#465159");
    else if (type === "symbol") {
      map.setPaintProperty(id, "text-color", "#b9c5bf");
      map.setPaintProperty(id, "text-halo-color", "#161b1e");
    }
  }
}

const styleUrl = () => `https://tiles.openfreemap.org/styles/${dark.matches ? "dark" : "positron"}`;

async function loadStreet() {
  const sheet = document.createElement("link");
  sheet.rel = "stylesheet";
  sheet.href = "https://unpkg.com/maplibre-gl@6.23.1/dist/maplibre-gl.css";
  sheet.integrity = "sha256-+T/hjl2XrgJTzSRmeB5fsPRFBPiVBrjXputZE8EKXwg=";
  sheet.crossOrigin = "";
  document.head.append(sheet);
  const { Map, AttributionControl, NavigationControl } = await import("maplibre-gl");
  const map = new Map({
    container: "tiles", style: styleUrl(), bounds: bounds(), fitBoundsOptions: { padding: padding(), maxZoom: 13 },
    attributionControl: false, cooperativeGestures: phone.matches, dragRotate: false, pitchWithRotate: false,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new AttributionControl({ compact: true, customAttribution: 'Route: <a href="https://project-osrm.org/">OSRM</a>' }));
  if (!phone.matches) map.addControl(new NavigationControl({ showCompass: false }), "top-right");
  map.on("style.load", () => { street = map; drawStreet(); });
  map.once("idle", () => {
    street = map;
    $("#pins").classList.add("street");
    if (view.stop) map.jumpTo({ center: [view.stop.lon, view.stop.lat], zoom: 10 });
    else showWhole(0);
    setPins();
    $("#tiles").classList.add("on");
    $("#sketch").style.visibility = "hidden";
    if (phone.matches) $("#tiles .maplibregl-compact-show")?.classList.remove("maplibregl-compact-show");
  });
  map.on("move", setPins);
  map.on("movestart", (event) => { if (event.originalEvent) $("#whole").hidden = !drive; });
  map.on("resize", setPins);
  dark.addEventListener("change", () => map.setStyle(styleUrl()));
}

function drawPins() {
  pins.length = 0;
  const [, start, finish] = drive.plan.map.features;
  for (const [end, letter] of [[start, "A"], [finish, "B"]]) {
    const node = element("div", letter, "pin end-pin");
    node.title = node.dataset.name = end.properties.label;
    pins.push({ node, at: end.geometry.coordinates });
  }
  for (const stop of drive.plan.fuel_stops) {
    const node = element("button", stop.number, "pin");
    node.type = "button";
    node.ariaLabel = `Stop ${stop.number}: ${stop.name}, ${stop.city}, ${stop.state}, ${money(stop.cost)}`;
    node.dataset.stop = stop.number;
    node.onclick = () => openStop(stop);
    pins.push({ node, at: [stop.lon, stop.lat] });
  }
  $("#pins").replaceChildren(...pins.map((pin) => pin.node), truck.node);
  setPins();
}
