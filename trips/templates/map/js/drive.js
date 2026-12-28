// The drive: everything about a plan by its mile, and the play button.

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
