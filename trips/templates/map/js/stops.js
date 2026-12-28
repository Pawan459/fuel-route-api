// The stops: the list, and what a press on one of them does.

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
