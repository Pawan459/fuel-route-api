// The page draws the answer itself, on its own outline of the USA. The street map comes later and
// slides in below the same pins, so a slow or missing map server holds nobody up.
const $ = (selector) => document.querySelector(selector);
const title = document.title;
const form = $("#form");
const fields = form.elements;
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const dark = matchMedia("(prefers-color-scheme: dark)");
const phone = matchMedia("(max-width: 820px)");
const money = (value) => "$" + value.toFixed(2);
const whole = (value) => Math.round(value).toLocaleString("en-US");
const TANK_MILES = 500, MPG = 10;
const EXAMPLES = [
  ["New York, NY", "Los Angeles, CA"], ["Seattle, WA", "Miami, FL"], ["Boston, MA", "Denver, CO"],
  ["Chicago, IL", "Houston, TX"], ["Dallas, TX", "Austin, TX"], ["San Francisco, CA", "New York, NY"],
];
const CITIES = `New York, NY|Los Angeles, CA|Chicago, IL|Houston, TX|Phoenix, AZ|Philadelphia, PA|San Antonio, TX
|San Diego, CA|Dallas, TX|Jacksonville, FL|Austin, TX|Fort Worth, TX|San Jose, CA|Columbus, OH|Charlotte, NC
|Indianapolis, IN|San Francisco, CA|Seattle, WA|Denver, CO|Oklahoma City, OK|Nashville, TN|Washington, DC
|El Paso, TX|Las Vegas, NV|Boston, MA|Detroit, MI|Portland, OR|Louisville, KY|Memphis, TN|Baltimore, MD
|Milwaukee, WI|Albuquerque, NM|Tucson, AZ|Sacramento, CA|Kansas City, MO|Atlanta, GA|Omaha, NE|Raleigh, NC
|Miami, FL|Minneapolis, MN|Tulsa, OK|Tampa, FL|New Orleans, LA|Cleveland, OH|Salt Lake City, UT|Cincinnati, OH
|Pittsburgh, PA|St. Louis, MO|Billings, MT|Boise, ID`.replaceAll("\n", "").split("|");

// Text from the server is always added as text, never as HTML.
function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function svg(tag, attributes, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.textContent = text;
  return node;
}

// ---------------------------------------------------------------- the drive

let drive = null; // the plan on the screen, with all that is worked out from it once

/** Everything about a plan by its mile: where it is, what is in the tank, whose fuel is burnt. */
function driveOf(plan) {
  const line = plan.map.features[0].geometry.coordinates;
  const far = [0];
  const rad = Math.PI / 180;
  for (let i = 1; i < line.length; i++) {
    const [x1, y1] = line[i - 1], [x2, y2] = line[i];
    far.push(far[i - 1] + Math.hypot((x2 - x1) * Math.cos((y1 + y2) / 2 * rad), y2 - y1));
  }
  const miles = plan.distance_miles;
  const scale = miles / (far.at(-1) || 1);
  let burnt = Math.min(plan.fuel.start_gallons * MPG, miles);
  const legs = [{ from: 0, to: burnt, stop: null }]; // the fuel in the order it is burnt
  for (const stop of plan.fuel_stops) {
    legs.push({ from: burnt, to: Math.min(burnt + stop.gallons * MPG, miles), stop });
    burnt += stop.gallons * MPG;
  }
  return { plan, line, far: far.map((value) => value * scale), miles, legs };
}

function placeAt(mile) {
  const { line, far } = drive;
  let low = 0, high = far.length - 1;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (far[middle] <= mile) low = middle; else high = middle;
  }
  const part = Math.min(1, Math.max(0, (mile - far[low]) / (far[high] - far[low] || 1)));
  return [0, 1].map((axis) => line[low][axis] + part * (line[high][axis] - line[low][axis]));
}

/** Miles left in the tank; at a stop, after filling up. */
function tankAt(mile) {
  const { plan } = drive;
  const bought = plan.fuel_stops.reduce((sum, s) => sum + (s.mile <= mile ? s.gallons : 0), 0);
  return Math.max(0, (plan.fuel.start_gallons + bought) * MPG - mile);
}

let mile = 0;

function driveTo(value) {
  if (!drive) return;
  mile = Math.min(Math.max(value, 0), drive.miles);
  const { legs, plan } = drive;
  const leg = legs.find((l) => mile < l.to) || legs.at(-1);
  const tank = tankAt(mile);
  const spent = plan.fuel_stops.reduce((sum, s) => sum + (s.mile <= mile ? s.cost : 0), 0);
  $("#d-mile").textContent = whole(mile);
  $("#d-tank").textContent = `${whole(tank)} mi`;
  $("#d-price").textContent = leg.stop ? `$${leg.stop.price_per_gallon.toFixed(3)}, stop ${leg.stop.number}` : "the start";
  $("#d-spent").textContent = money(spent);
  const scrub = $("#scrub");
  scrub.value = mile;
  scrub.ariaValueText = `Mile ${whole(mile)}, ${whole(tank)} miles in the tank, ${money(spent)} spent`;
  $("#head").style.transform = $("#knob").style.transform = `translateX(${chart.x(mile)}px)`;
  truck.at = placeAt(mile);
  setPin(truck);
}

// Plays by itself once, slows down at each stop, and gives way to the first touch.
let playing = 0;

function play() {
  if (!drive) return;
  closeStop();
  if (mile >= drive.miles - 1) driveTo(0);
  $("#play").ariaPressed = true;
  $("#play").ariaLabel = "Pause the drive";
  const pace = drive.miles / Math.min(14, 5 + drive.miles / 350); // miles a second
  let before = performance.now(), resting = 0;
  const step = (now) => {
    const seconds = Math.min((now - before) / 1000, 0.05);
    before = now;
    if (resting > 0) resting -= seconds;
    else {
      const next = mile + pace * seconds;
      const stop = drive.plan.fuel_stops.find((s) => s.mile > mile && s.mile <= next);
      if (stop) resting = 0.5;
      select(stop ? stop.number : resting < 0 ? selected : 0);
      driveTo(stop ? stop.mile : next);
      if (mile >= drive.miles) return pause();
    }
    playing = requestAnimationFrame(step);
  };
  playing = requestAnimationFrame(step);
}

function pause() {
  cancelAnimationFrame(playing);
  playing = 0;
  $("#play").ariaPressed = false;
  $("#play").ariaLabel = "Play the drive";
}

// ---------------------------------------------------------------- the chart

const chart = { x: () => 0, dots: [] };

/** Above: the price of every station by its mile, and the fuel that is burnt. Below: the tank. */
function drawChart() {
  const box = $("#chart");
  const width = box.clientWidth, height = box.clientHeight;
  if (!drive || !width) return;
  const { plan, miles, legs } = drive;
  const left = 40, right = width - 10, top = 8, tankBottom = height - 20, tankTop = tankBottom - 40;
  const bottom = tankTop - 12;
  chart.x = (value) => left + (right - left) * value / miles;
  const prices = plan.map.features[0].properties.station_prices;
  const sorted = prices.map((p) => p[1]).sort((a, b) => a - b);
  const used = plan.fuel_stops.map((s) => s.price_per_gallon);
  // A few odd prices would press all the others together, so the scale leaves them out.
  const low = Math.min(...used, sorted[0] ?? 3) - 0.06;
  const high = Math.max(...used, sorted[Math.floor(sorted.length * 0.97)] ?? 4, low + 0.4);
  const y = (price) => bottom - (bottom - top) * (price - low) / (high - low);
  const parts = [];
  for (const price of [low + 0.06, high]) {
    const at = y(price);
    parts.push(svg("path", { class: "grid", d: `M${left} ${at}H${right}` }),
      svg("text", { x: 0, y: at + 4 }, "$" + price.toFixed(2)));
  }
  const step = [50, 100, 200, 250, 500, 1000].find((s) => (right - left) * s / miles > 56) || 1000;
  for (let at = 0; at <= miles; at += step) {
    const last = chart.x(at) > right - 16;
    parts.push(svg("text", { x: chart.x(at), y: height - 2, "text-anchor": at ? (last ? "end" : "middle") : "start" },
      at ? whole(at) : "0 miles"));
  }
  const dots = prices.filter((p) => p[1] <= high).map(([m, p]) => `M${chart.x(m).toFixed(1)} ${y(p).toFixed(1)}h0`);
  parts.push(svg("path", { class: "dots", d: dots.join("") || "M0 0" }));

  // The tank: down with every mile, up at every stop.
  const level = (value) => tankBottom - (tankBottom - tankTop) * Math.min(value / TANK_MILES, 1);
  let tank = plan.fuel.start_gallons * MPG, at = 0;
  let shape = `M${chart.x(0)} ${tankBottom}V${level(tank)}`;
  for (const stop of plan.fuel_stops) {
    tank -= stop.mile - at;
    at = stop.mile;
    shape += `L${chart.x(at)} ${level(tank)}`;
    tank += stop.gallons * MPG;
    shape += `V${level(tank)}`;
  }
  shape += `L${chart.x(miles)} ${level(tank - (miles - at))}V${tankBottom}z`;
  parts.push(svg("path", { class: "tank", d: shape }), svg("text", { x: 0, y: tankTop + 24 }, "Tank"));

  if (legs[0].to > 0) parts.push(svg("path", { class: "free", d: `M${left} ${bottom}H${chart.x(legs[0].to)}` }));
  let numbered = -Infinity;
  for (const { to, stop } of legs.slice(1)) {
    const at = chart.x(stop.mile), up = y(stop.price_per_gallon);
    const roomy = at - numbered > 20;
    const half = roomy ? 9 : 4;
    parts.push(svg("path", { class: "fuel", d: `M${at} ${up}H${chart.x(to)}` }),
      svg("rect", { x: at - half, y: up - half, width: 2 * half, height: 2 * half, rx: roomy ? 5 : 4 }));
    if (!roomy) continue;
    parts.push(svg("text", { class: "n", x: at, y: up + 4 }, stop.number));
    numbered = at;
  }
  chart.dots = prices.filter((p) => p[1] <= high).map(([m, p]) => ({ x: chart.x(m), y: y(p), mile: m, price: p }));
  box.replaceChildren(...parts);
  $("#scrub").style.left = left - 8 + "px";
  $("#scrub").style.width = right - left + 16 + "px";
  driveTo(mile);
}

/** The station under the mouse says its price. */
$("#scrub").addEventListener("pointermove", (event) => {
  const box = $("#chart").getBoundingClientRect(), tip = $("#tip");
  const x = event.clientX - box.left, y = event.clientY - box.top;
  let near = null, least = 14;
  for (const dot of event.pointerType === "mouse" && !event.buttons ? chart.dots : []) {
    const off = Math.hypot(dot.x - x, dot.y - y);
    if (off < least) [near, least] = [dot, off];
  }
  tip.hidden = !near;
  if (!near) return;
  tip.textContent = `$${near.price.toFixed(3)} at mile ${whole(near.mile)}`;
  const left = Math.min(near.x + 12, box.width - tip.offsetWidth), top = Math.max(near.y - 32, -10);
  tip.style.transform = `translate(${left}px,${top}px)`;
  tip.style.setProperty("--dot-x", `${near.x - left}px`);
  tip.style.setProperty("--dot-y", `${near.y - top}px`);
});
$("#scrub").addEventListener("pointerleave", () => { $("#tip").hidden = true; });

// ---------------------------------------------------------------- the map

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

// ---------------------------------------------------------------- the stops

let selected = 0;

function select(number) {
  if (number === selected) return;
  selected = number;
  for (const node of document.querySelectorAll("[data-stop]")) node.ariaPressed = node.dataset.stop == number;
}

/** Back from one stop, or from a map that was moved, to the whole drive. */
function closeStop() {
  select(0);
  document.querySelector(".more")?.remove();
  if (view.stop || !$("#whole").hidden) showWhole();
}

/** A press on a stop, in the list or on the map: all three pictures go to it. */
function openStop(stop, fromList = false) {
  pause();
  const row = document.querySelector(`.stop[data-stop="${stop.number}"]`);
  const again = row.nextElementSibling?.matches(".more");
  if (again) return closeStop();
  document.querySelector(".more")?.remove();
  select(stop.number);
  driveTo(stop.mile);
  const more = element("div", "", "more");
  more.append(element("div", `${stop.address}, ${stop.city}, ${stop.state}`),
    element("div", `Arrives with ${whole(stop.range_left_on_arrival)} miles left in the tank. The town is ` +
      `${stop.miles_from_route.toFixed(1)} miles from the route.`));
  const link = element("a", "Open in Google Maps");
  link.href = "https://www.google.com/maps/search/?api=1&query=" +
    encodeURIComponent(`${stop.name}, ${stop.address}, ${stop.city}, ${stop.state}`);
  link.target = "_blank";
  link.rel = "noopener";
  more.append(link);
  row.after(more);
  if (!fromList && !phone.matches) row.scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
  if (fromList && phone.matches) $("#map").scrollIntoView({ block: "start", behavior: calm.matches ? "auto" : "smooth" });
  view.stop = stop;
  if (street) street.flyTo({ center: [stop.lon, stop.lat], zoom: 10, duration: calm.matches ? 0 : 900 });
  else { drawSketch(); setPins(); }
  $("#whole").hidden = false;
}

function drawStops() {
  const { plan } = drive;
  $("#count").hidden = !plan.fuel_stops.length;
  $("#count").textContent = plan.fuel_stops.length === 1 ? "1 stop" : `${plan.fuel_stops.length} stops`;
  $("#stops").replaceChildren(...plan.fuel_stops.map((stop) => {
    const row = element("button", "", "stop");
    row.type = "button";
    row.dataset.stop = stop.number;
    row.ariaPressed = false;
    const text = element("span");
    text.append(element("strong", stop.name),
      element("small", `${stop.city}, ${stop.state}, mile ${whole(stop.mile)}`),
      element("small", `${stop.gallons.toFixed(1)} gal at $${stop.price_per_gallon.toFixed(3)}`));
    const left = stop.range_left_on_arrival;
    if (left < 50) text.append(element("small", `Arrives with ${whole(left)} miles in the tank`, "low"));
    row.append(element("span", stop.number, "pin"), text, element("b", money(stop.cost)));
    row.onclick = () => openStop(stop, true);
    const item = document.createElement("li");
    item.append(row);
    return item;
  }));
  $("#summary").textContent = plan.summary;
  $("#spare").hidden = !plan.fuel_stops.some((stop) => stop.range_left_on_arrival < 50);

  // Google's address takes nine stops at most.
  const some = plan.fuel_stops.slice(0, 9);
  const at = (s) => `${s.name}, ${s.address}, ${s.city}, ${s.state}`;
  $("#take").hidden = !some.length;
  $("#take").textContent = some.length < plan.fuel_stops.length
    ? "Take the first 9 stops along in Google Maps" : "Take the stops along in Google Maps";
  $("#take").href = "https://www.google.com/maps/dir/?" + new URLSearchParams({
    api: 1, origin: plan.start.label, destination: plan.finish.label, travelmode: "driving",
    waypoints: some.map(at).join("|"),
  });
}

// ---------------------------------------------------------------- the answer

let shown = 0; // dollars on the screen

function count(to) {
  const from = shown, began = performance.now(), node = $("#total");
  shown = to;
  if (calm.matches || from === to) return void (node.textContent = money(to));
  const step = (now) => {
    if (shown !== to) return; // a newer answer counts now
    const part = Math.min((now - began) / 450, 1);
    node.textContent = money(from + (to - from) * (1 - (1 - part) ** 3));
    if (part < 1) requestAnimationFrame(step);
  };
  step(began);
}

function show(plan, sameRoad) {
  const { fuel, fuel_stops: stops } = plan;
  drive = driveOf(plan);
  selected = 0;
  $("#error").hidden = true;
  $("#result").hidden = false;
  $("#total").classList.toggle("words", !stops.length);
  if (stops.length) count(fuel.total_cost);
  else { shown = 0; $("#total").textContent = "No stop needed"; }
  const hours = Math.floor(plan.driving_hours), minutes = Math.round((plan.driving_hours % 1) * 60);
  const tank = fuel.start_gallons, full = tank === TANK_MILES / MPG;
  const worth = `${full ? "The full tank" : `The ${+tank.toFixed(1)} gallons`} at the start`;
  $("#facts").textContent = `${stops.length ? "of fuel on the way" : "$0 of fuel on the way"}, ` +
    `${whole(plan.distance_miles)} miles, ${hours ? hours + " h " : ""}${minutes} min\n` +
    (tank ? `${worth}, worth ${money(fuel.starting_fuel.worth)}, ${full ? "is" : "are"} not counted` : "Every gallon is counted");
  const habit = fuel.filling_up_when_nearly_empty;
  const saved = stops.length && habit ? habit.total_cost - fuel.total_cost : 0;
  $("#saves").hidden = saved < 1;
  $("#saves").textContent = `${money(saved)} less than filling up when nearly empty`;

  $("#effect").textContent = `${money(fuel.total_cost)}, ${stops.length === 1 ? "1 stop" : stops.length + " stops"}`;
  const best = fuel.lowest_possible, spare = best.stops - stops.length;
  $("#lowest").hidden = !stops.length;
  $("#lowest span").textContent = spare > 0
    ? `The lowest possible price is ${money(best.total_cost)}, with ${best.stops} stops.`
    : "This is the lowest possible price on this route.";
  $("#lowest button").hidden = spare <= 0;
  $("#lowest button").textContent = "Show that plan";

  $("#chosen").replaceChildren();
  for (const field of ["start", "finish"]) {
    if (!plan[field].note) continue;
    const box = element("div", plan[field].note);
    const more = document.createElement("details");
    more.append(element("summary", "Choose another"), choices(plan[field].alternatives, field, plan[field].label));
    box.append(more);
    $("#chosen").append(box);
  }
  drawStops();
  drawPins();
  drawSketch();
  $("#road").hidden = false;
  $("#scrub").max = drive.miles;
  if (!sameRoad) {
    pause();
    mile = 0;
    drawStreet();
    showWhole(street ? 700 : 0);
  }
  drawChart();
  setPins();
  $("#said").textContent = plan.summary;
  document.title = `${plan.start.label} to ${plan.finish.label}`;
}

// Buttons that put another place of the same name into the form: "City, ST" if that is enough.
function choices(places, field, used = "") {
  const list = element("div", "", "options");
  const states = [used, ...places.map((place) => place.name)].map((name) => name.slice(-2));
  for (const place of places) {
    const unique = states.filter((state) => state === place.name.slice(-2)).length === 1;
    const choice = element("button", place.name + (place.county && ` (${place.county})`));
    choice.type = "button";
    choice.onclick = () => {
      fields[field].value = unique ? place.name : place.coordinates;
      $(".go").focus(); // the pressed one is about to go away
      form.requestSubmit();
    };
    choice.hidden = list.children.length >= 8;
    list.append(choice);
  }
  if (places.length > 8) {
    const all = element("button", `${places.length - 8} more`, "all");
    all.type = "button";
    all.onclick = () => {
      for (const choice of list.children) choice.hidden = false;
      all.remove();
    };
    list.append(all);
  }
  return list;
}

function examples() {
  return EXAMPLES.map(([start, finish]) => {
    const example = element("button", `${start.split(",")[0]} to ${finish.split(",")[0]}`);
    example.type = "button";
    example.onclick = () => {
      [fields.start.value, fields.finish.value] = [start, finish];
      const behavior = calm.matches ? "auto" : "smooth";
      scrollTo({ top: 0, behavior });
      $("aside").scrollTo({ top: 0, behavior });
      go();
    };
    return example;
  });
}

for (const field of [fields.start, fields.finish]) field.onfocus = () => field.select();

const NAMES = { start: "Start", finish: "Finish", start_gallons: "Fuel at the start", stop_cost: "A stop must save",
  reserve_miles: "Keep in the tank" };

/** An error in the words of somebody who wants to drive: what it is, and what helps. */
function explain(error) {
  const typed = error.field && fields[error.field].value;
  if (error.code === "ambiguous_place") return [`Which ${typed}?`, `${error.options.length} places have that name.`];
  if (error.code === "place_not_found") return [`"${typed}" was not found`, "Try the city and the state, like Dallas, TX."];
  if (error.code === "outside_usa") return ["Only trips within the USA", error.message];
  if (error.needed_gallons) {
    return ["Not enough fuel at the start", `It takes ${error.needed_gallons} gallons to reach the first station.`];
  }
  if (error.gap_miles) {
    const [from, to] = error.gap_miles;
    return ["This trip cannot be driven on one tank", `The price list has no station for ${whole(to - from)} miles, ` +
      `from mile ${whole(from)} to mile ${whole(to)}. A tank lasts ${TANK_MILES}.`];
  }
  if (error.fields) {
    return ["Please check", Object.entries(error.fields).map(([name, text]) => `${NAMES[name] || name}: ${text}`).join(" ")];
  }
  return [error.message, ""];
}

/** Every error leads on: other places, enough fuel, or another try. */
function fail(error) {
  document.title = title;
  view.stop = null;
  pause();
  drive = asked = null;
  $("#result").hidden = $("#road").hidden = $("#count").hidden = $("#whole").hidden = $("#take").hidden = $("#spare").hidden = true;
  $("#chosen").replaceChildren();
  $("#stops").replaceChildren();
  $("#pins").replaceChildren();
  $("#summary").textContent = $("#effect").textContent = "";
  drawSketch();
  drawStreet();
  showWhole();
  const options = choices(error.options || [], error.field);
  if (error.needed_gallons) {
    const more = element("button", `Start with ${error.needed_gallons} gallons`);
    more.type = "button";
    more.onclick = () => { setTank(error.needed_gallons); form.requestSubmit(); };
    options.append(more);
  }
  if (error.again) {
    const again = element("button", "Try again");
    again.type = "button";
    again.onclick = () => plan();
    options.append(again);
  }
  if (!options.children.length) options.append(...examples().slice(0, 3));
  const [first, rest] = explain(error);
  $("#error p").replaceChildren(element("strong", first), rest);
  $("#error .options").replaceWith(options);
  $("#error").hidden = false;
}

// ---------------------------------------------------------------- the question

const sliders = [$("#gallons"), $("#saving"), $("#reserve")];
for (const slider of sliders) slider.dataset.step = slider.step;

let request = new AbortController();
let asked = null; // the question that the plan on the screen answers
let asking = ""; // the question that is on its way

const question = () => new URLSearchParams([...new FormData(form)].map(([name, value]) => [name, value.trim()]));

// Not `disabled`, which would take the keyboard focus away.
function setBusy(busy) {
  $(".go").ariaDisabled = busy;
  $(".go").textContent = busy ? "Planning" : "Plan trip";
}

async function plan() {
  request.abort();
  request = new AbortController();
  const { signal } = request;
  const query = question();
  const sameRoad = drive && asked?.get("start") === query.get("start") && asked.get("finish") === query.get("finish");
  asking = String(query);
  if (!sameRoad) {
    pause();
    setBusy(true);
    $("#error").hidden = true;
    $("#result").hidden = false;
    $("#result").classList.add("busy");
    $("#lowest").hidden = $("#saves").hidden = true;
    $("main").classList.add("busy"); // what it shows is the trip before
  }
  const slow = setTimeout(() => {
    $("#wait").textContent = "This trip is new here. The free server may have to wake up first, which can take a minute.";
    $("#wait").hidden = false;
  }, 2500);
  let failed = null;
  try {
    const response = await fetch(`${API}?${query}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(90_000)]) });
    const body = await response.json();
    if (response.ok) {
      show(body, sameRoad);
      asked = query;
    } else {
      failed = { ...body.error, again: response.status >= 500 };
    }
  } catch {
    if (!signal.aborted) {
      failed = { message: navigator.onLine ? "The server did not answer." : "You are offline.", again: true };
    }
  }
  clearTimeout(slow);
  if (signal.aborted) return; // another trip has taken its place
  $("#wait").hidden = true;
  $("#result").classList.remove("busy");
  $("main").classList.remove("busy");
  setBusy(false);
  asking = "";
  if (failed && sameRoad) { // a slider went too far: the plan stays, dimmed, and the slider says why
    $("main").classList.add("busy");
    $("#effect").textContent = failed.needed_gallons
      ? `Needs ${failed.needed_gallons} gal to reach a station` : explain(failed)[0];
    return $("#effect").classList.add("no");
  }
  $("#effect").classList.remove("no");
  if (failed) return fail(failed);
  if (!sameRoad && !calm.matches) play();
}

function setTank(gallons) {
  $("#gallons").value = gallons;
  labels();
}

function labels() {
  const gallons = Number($("#gallons").value), saving = Number($("#saving").value), kept = Number($("#reserve").value);
  $("#gallons-out").textContent = `${+gallons.toFixed(1)} gal, ${whole(gallons * MPG)} miles`;
  $("#saving-out").textContent = saving ? "$" + +saving.toFixed(2) : "$0, price only";
  $("#reserve-out").textContent = kept ? `${+kept.toFixed(1)} miles` : "nothing";
}

/** Reads a trip from the address. False if it holds none. */
function readAddress() {
  form.reset();
  const query = new URLSearchParams(location.search);
  $("#saving").max = Math.max(50, Number(query.get("stop_cost")) || 0);
  for (const slider of sliders) { // an address may hold half a gallon, a finger may not
    const value = Number(query.get(slider.name) ?? slider.defaultValue);
    slider.step = value % slider.dataset.step ? "any" : slider.dataset.step;
  }
  for (const [name, value] of query) if (fields[name]) fields[name].value = value;
  labels();
  return Boolean(fields.start.value && fields.finish.value);
}

// The address holds the trip: /?start=Dallas, TX&finish=Denver, CO opens with the plan, and the
// back button returns to the trip before. Without a trip, an example shows what the page does.
function openAddress() {
  if (!readAddress()) [fields.start.value, fields.finish.value] = EXAMPLES[0];
  return plan();
}

function go(replace = false) {
  const query = "?" + question();
  if (query !== location.search) history[replace ? "replaceState" : "pushState"](null, "", query);
  return plan();
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (asking === String(question())) return; // pressed twice
  document.activeElement?.blur?.(); // the keyboard of a phone covers the answer
  go();
});

$("#swap").onclick = () => {
  [fields.start.value, fields.finish.value] = [fields.finish.value, fields.start.value];
  if (fields.start.value && fields.finish.value) go();
};

// A slider plans again while it moves: the road is known, so an answer takes about a millisecond.
let pending = 0;
for (const slider of sliders) {
  slider.addEventListener("input", () => {
    slider.step = slider.dataset.step;
    labels();
    clearTimeout(pending);
    pending = setTimeout(() => {
      if (asked) for (const end of ["start", "finish"]) fields[end].value = asked.get(end); // not a half-typed city
      go(true);
    }, 60);
  });
}
$("#spare").onclick = () => { $("#reserve").value = 50; labels(); go(); };
$("#lowest button").onclick = () => { $("#saving").value = 0; labels(); go(); };

$("#play").onclick = () => (playing ? pause() : play());
$("#scrub").addEventListener("input", (event) => { pause(); closeStop(); driveTo(Number(event.target.value)); });
$("#whole").onclick = closeStop;
document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });

$("#cities").append(...CITIES.map((city) => new Option("", city)));
$("#examples").append(...examples());

new ResizeObserver(() => { drawSketch(); drawChart(); setPins(); }).observe($("#map"));
new ResizeObserver(drawChart).observe($("#chart"));
addEventListener("popstate", openAddress);
// First the answer, then the megabyte of the street map; on a line that counts its bytes, never.
openAddress().then(() => {
  document.body.classList.remove("first");
  if (!navigator.connection?.saveData) loadStreet().catch(() => {});
});
