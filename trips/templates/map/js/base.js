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
