// The chart below the map: prices and burnt fuel above, the tank below.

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
