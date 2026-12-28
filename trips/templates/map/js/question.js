// The question: the form, the sliders, the address, and the start of the page.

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
