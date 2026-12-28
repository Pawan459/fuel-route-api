// The answer in words, and every error with a way forward.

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
