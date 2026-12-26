"use strict";

const $ = id => document.getElementById(id);
const {now, depot, routes: original, absences, overruns} = JSON.parse($("data").textContent);
const clock = t => String(Math.floor(t / 60) % 24).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0")
  + (t >= 1440 ? " +1d" : "");
const range = (start, end) => clock(start % 1440) + "–" + clock(end);
const period = stop => stop.start === null ? range(...stop.planned) : range(stop.start, stop.finish);
const label = name => name[0].toUpperCase() + name.slice(1);
const color = route => "route-" + routes.indexOf(route);
let routes, visits, current, end;

function consequence(stop) {
  const issues = [];
  if (stop.start === null) {
    issues.push("Uncovered");
    if (stop.missed_lock) issues.push("Lock conflict");
  } else if (stop.active) {
    const extra = stop.finish - stop.planned[1];
    if (extra) issues.push(`${extra} min overrun`);
  } else if (stop.start > stop.planned[0]) {
    const delay = stop.start - stop.planned[0];
    issues.push(stop.missed_lock ? `Lock missed by ${delay} min` : `${delay} min late`);
  }
  if (stop.past_window) issues.push(`${stop.past_window} min past window`);
  return issues.join(" · ");
}

function severity(stop) {
  if (stop.start === null || stop.missed_lock || stop.past_window) return "conflict";
  return stop.finish > stop.planned[1] ? "changed" : "";
}

function add(parent, tag, kind, text) {
  const element = document.createElement(tag);
  element.className = kind;
  if (text !== undefined) element.textContent = text;
  parent.append(element);
  return element;
}

function svg(parent, tag, attrs) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  parent.append(element);
  return element;
}

function icon(parent, name) {
  svg(svg(parent, "svg", {"aria-hidden": true}), "use", {href: "#" + name});
}

function inspect(button, stop) {
  select(visits.findIndex(entry => entry.stop === stop));
  const inspector = $("inspector");
  inspector.scrollIntoView({block: "nearest"});
  // Keep focus on the visit unless revealing its details moved it off screen.
  const bounds = button.getBoundingClientRect();
  if (bounds.top < 0 || bounds.bottom > innerHeight) inspector.focus({preventScroll: true});
}

function visitButton(parent, kind, route, stop) {
  const button = add(parent, "button", kind + " " + color(route));
  const status = stop.active ? "in progress, locked" : stop.locked ? "locked" : "flexible";
  const time = (stop.start === null ? "Planned " : "") + period(stop);
  button.dataset.visit = stop.id;
  button.dataset.impact = severity(stop);
  if (stop.start === null) button.classList.add("uncovered");
  button.title = [stop.site, stop.id, "Tech " + route.tech, time, status, consequence(stop)].filter(Boolean).join(" · ");
  button.setAttribute("aria-label", button.title);
  button.onclick = () => inspect(button, stop);
  return button;
}

// Only the positions are illustrative. Connect sites in the planner's route order.
const sites = new Map();
function makeMap() {
  $("map").replaceChildren($("paths"));
  $("key").replaceChildren();
  sites.clear();
  for (const name of [depot, ...new Set(visits.map(v => v.stop.site))]) {
    const site = add($("map"), "div", "site");
    site.dataset.site = name;
    sites.set(name, site);
    const title = add(site, "strong", "");
    if (name === depot) icon(title, "depot");
    title.append(name);
    if (name === depot) continue;
    const choices = add(site, "div", "choices");
    for (const {route, stop} of visits.filter(v => v.stop.site === name)) {
      const pin = visitButton(choices, "pin", route, stop);
      if (stop.active) add(pin, "i", "dot");
      pin.append(route.tech);
      if (stop.locked) icon(pin, "lock");
    }
  }
  for (const route of routes) {
    const key = add($("key"), "span", color(route));
    add(key, "i", "sample");
    key.append("Tech " + route.tech + (route.ready === null ? " absent" : ""));
    if (route.ready === null) key.classList.add("absent");
  }
}

function drawPaths() {
  const paths = $("paths");
  paths.replaceChildren();
  const defs = svg(paths, "defs", {});
  const lanes = [];
  for (const route of routes) {
    if (route.ready === null) continue;
    const names = [route.location, ...route.stops.map(v => v.site), depot];
    for (let i = 1; i < names.length; i++) {
      const from = names[i - 1], to = names[i];
      if (from !== to) lanes.push({route, from, to});
    }
  }
  for (const {route, from, to} of lanes) {
    const a = sites.get(from), b = sites.get(to);
    const x = a.offsetLeft, y = a.offsetTop, dx = b.offsetLeft - x, dy = b.offsetTop - y;
    // Fan out shared legs, including opposite directions, around their midpoint.
    const shared = lanes.filter(l => (l.from === from && l.to === to) || (l.from === to && l.to === from));
    const lane = shared.findIndex(l => l.route === route && l.from === from);
    const bend = (lane - (shared.length - 1) / 2) * (from < to ? 1 : -1) * 0.16;
    const mx = x + dx / 2 - bend * dy, my = y + dy / 2 + bend * dx;
    const d = `M${x} ${y} Q${mx - dx / 4} ${my - dy / 4} ${mx} ${my} T${x + dx} ${y + dy}`;
    const id = "arrow-" + defs.childElementCount;
    const marker = svg(defs, "marker", {id, markerWidth: 12, markerHeight: 12,
      refX: 6, refY: 6, orient: "auto", markerUnits: "userSpaceOnUse"});
    svg(marker, "path", {d: "M1 0 12 6 1 12Z", class: color(route)});
    svg(paths, "path", {d, class: color(route), "marker-mid": `url(#${id})`,
      "data-from": from, "data-to": to, "data-tech": route.tech});
  }
}

const start = Math.floor(Math.min(now, ...original.flatMap(r => r.stops.map(s => s.start))) / 60) * 60;
const position = t => (t - start) / (end - start) * 100 + "%";

function interval(node, from, to) {
  node.style.left = position(from);
  node.style.width = position(start + to - from);
}

function drive(track, from, to) {
  if (from === null || from === to) return;
  const leg = add(track, "span", "drive", `${to - from} min drive`);
  leg.title = "Drive " + range(from, to);
  interval(leg, from, to);
}

function makeSchedule() {
  const rows = $("rows");
  rows.replaceChildren();
  rows.scrollLeft = 0;
  // Keep the original time span when a route disappears. Extend it for late returns.
  end = Math.ceil(Math.max(...original.map(r => r.back), ...routes.map(r => r.back)) / 30) * 30;
  rows.style.setProperty("--track-width", (end - start) / 30 * (end >= 1440 ? 120 : 74) + "px");
  const headings = add(rows, "div", "row headings");
  add(headings, "span", "", "Technician");
  add(headings, "span", "", "At " + clock(now));
  const axis = add(headings, "div", "axis");
  add(headings, "span", "", "Shift / return");
  for (let t = start; t <= end; t += 30) {
    if (Math.abs(t - now) >= 15) add(axis, "span", "", clock(t)).style.left = position(t);
  }
  add(axis, "b", "", clock(now)).style.left = position(now);
  rows.style.setProperty("--half-hour", position(start + 30));
  rows.style.setProperty("--now", position(now));

  for (const route of routes) {
    const row = add(rows, "div", "row technician " + color(route));
    const who = add(row, "div", "who");
    add(who, "strong", "", "Tech " + route.tech);
    add(who, "span", "", route.skills.map(label).join(" · "));
    const state = add(row, "div", "state");
    const absent = route.ready === null;
    const busy = route.stops.some(s => s.active);
    if (absent) {
      row.classList.add("absent");
      add(state, "strong", "", "Absent");
      add(state, "span", "", route.stops.length + " uncovered");
    } else {
      add(state, "strong", "", route.location + (busy ? " · Active" : ""));
      add(state, "span", "", (route.shift[0] > now ? "Starts " : "Ready ") + clock(route.ready));
    }
    const track = add(row, "div", "track");
    track.dataset.now = clock(now);
    if (route.shift[0] > start) interval(add(track, "i", "off"), start, route.shift[0]);
    if (route.shift[1] < end) interval(add(track, "i", "off"), route.shift[1], end);
    if (route.overtime) interval(add(track, "i", "overtime"), route.shift[1], route.back);
    for (const stop of route.stops) {
      drive(track, stop.depart, stop.arrive);
      const bar = visitButton(track, "bar", route, stop);
      if (absent) interval(bar, ...stop.planned);
      else interval(bar, stop.start, stop.finish);
      const title = add(bar, "strong", "");
      if (stop.locked) icon(title, "lock");
      title.append(stop.site);
      add(bar, "span", "", period(stop));
      if (stop.active) bar.classList.add("active");
    }
    if (!absent) drive(track, route.stops.at(-1).finish, route.back);
    const shift = add(row, "div", "shift");
    add(shift, "strong", "", range(...route.shift));
    add(shift, "span", "", absent ? "No return" : "Back " + clock(route.back));
    if (route.overtime) add(shift, "b", "warning", route.overtime + " min overtime");
  }
  checkWidth();
}

function checkWidth() {
  const rows = $("rows");
  const scrollable = rows.scrollWidth > rows.clientWidth;
  $("scroll-hint").hidden = !scrollable;
  rows.tabIndex = scrollable ? 0 : -1;
}

function select(index) {
  current = (index + visits.length) % visits.length;
  const {route, stop} = visits[current];
  for (const button of document.querySelectorAll("[data-visit]")) {
    button.setAttribute("aria-pressed", button.dataset.visit === stop.id);
  }
  $("map").dataset.route = color(route);
  $("position").textContent = `${current + 1} of ${visits.length}`;
  const detail = $("detail");
  detail.className = color(route);
  detail.replaceChildren();
  const head = add(detail, "div", "visit");
  add(head, "h3", "", stop.site);
  add(head, "span", "code", stop.id);
  const uncovered = stop.start === null;
  const badge = add(head, "span", "badge", uncovered ? "Uncovered" : stop.active ? "In progress" : "Upcoming");
  if (stop.active) badge.classList.add("live");
  if (uncovered) badge.classList.add("warning");
  const service = add(detail, "div", "service");
  add(service, "strong", "", period(stop));
  if (uncovered) service.append("Planned");
  else service.append(stop.active ? `${stop.finish - now} min left` : `${stop.finish - stop.start} min`);

  if (!uncovered && severity(stop)) {
    const note = add(detail, "div", "effect " + severity(stop));
    add(note, "span", "", "Planned " + range(...stop.planned));
    add(note, "strong", "", consequence(stop));
  }

  const facts = add(detail, "dl", "");
  function fact(name, text) {
    add(facts, "dt", "", name);
    return add(facts, "dd", "", text);
  }
  fact("Customer window", range(...stop.window));
  fact("Required skill", label(stop.skill));
  const lock = fact("Commitment", "");
  if (stop.locked) icon(lock, "lock");
  lock.append(stop.missed_lock ? "Lock conflict" : stop.locked ? "Locked" : "Flexible");
  if (stop.missed_lock) lock.className = "warning";
  fact(uncovered ? "Original technician" : "Assigned to", "Tech " + route.tech).className = "assigned";
  if (uncovered) {
    fact("Service needed", (stop.planned[1] - stop.planned[0]) + " min");
    const message = stop.locked ? "The locked assignment cannot be kept." : "This visit needs cover.";
    add(detail, "div", "follow conflict", `Tech ${route.tech} is absent. ${message}`);
    return;
  }
  const count = route.stops.length;
  fact("Route service left", `${count} ${count === 1 ? "visit" : "visits"} · ${route.service_left} min`);

  const next = route.stops[route.stops.indexOf(stop) + 1];
  const arrival = next ? next.arrive : route.back;
  const drive = arrival - stop.finish;
  const follow = add(detail, "div", "follow");
  const title = add(follow, "strong", "");
  icon(title, next ? "pin" : "depot");
  title.append(next ? `Next · ${next.site} at ${clock(next.start)}` : `Back to ${depot} at ${clock(arrival)}`);
  const spare = next ? next.start - arrival : route.shift[1] - arrival;
  let margin = `${spare} min ${next ? "before service" : "to shift end"}`;
  if (next && !spare) margin = "No time to spare";
  if (route.overtime && !next) margin = route.overtime + " min past shift end";
  if (next && next.start > next.planned[0]) margin = (next.start - next.planned[0]) + " min late";
  if (next ? next.missed_lock || next.past_window : route.overtime) follow.classList.add("conflict");
  add(follow, "span", "", `${drive} min drive · ${margin}`);
}

function showImpact(route) {
  const impact = $("impact");
  impact.replaceChildren();
  impact.hidden = !route;
  if (!route) {
    $("announcement").textContent = "Original day restored";
    return;
  }
  const messages = [];
  for (const stop of route.stops) {
    const button = add(impact, "button", severity(stop));
    const title = add(button, "strong", "", stop.site);
    if (stop.locked) icon(title, "lock");
    add(title, "span", "", (stop.start === null ? "Planned " : "") + period(stop));
    icon(title, "forward");
    const effect = consequence(stop) || (stop.start === stop.arrive
      ? "On time · No time to spare" : `On time · ${stop.start - stop.arrive} min spare`);
    add(button, "span", "", effect);
    messages.push(`${stop.site} · ${effect}`);
    button.onclick = () => inspect(button, stop);
  }
  const summary = add(impact, "div", route.overtime ? "conflict" : "");
  if (route.ready === null) {
    const count = route.stops.length;
    add(summary, "strong", "", `Tech ${route.tech} absent`);
    add(summary, "span", "", count === 1 ? "1 visit needs cover" : `${count} visits need cover`);
  } else {
    add(summary, "strong", "", `Depot return · ${clock(route.back)}`);
    add(summary, "span", "", route.overtime
      ? `${route.overtime} min past shift end · Not approved`
      : `${route.shift[1] - route.back} min to shift end`);
  }
  $("announcement").textContent = [`Tech ${route.tech} forecast`, ...messages, summary.innerText].join(". ");
}

// Each simulation replaces just one original route. Scenarios never accumulate.
function show(route = null) {
  const absence = route?.ready === null;
  const overrun = route !== null && !absence;
  $("absence").setAttribute("aria-pressed", absence);
  $("overrun").setAttribute("aria-pressed", overrun);
  $("reset").setAttribute("aria-disabled", !route);
  $("baseline").hidden = !!route;
  $("absence-controls").hidden = !absence;
  $("overrun-controls").hidden = !overrun;
  $("minutes").setAttribute("aria-invalid", "false");
  $("error").textContent = "";
  const previous = visits?.[current];
  routes = original.map(r => r.tech === route?.tech ? route : r);
  visits = routes.flatMap(r => r.stops.map(stop => ({route: r, stop})));
  $("schedule-label").textContent = route ? "Team forecast" : "Team schedule";
  const locked = visits.filter(v => v.stop.locked).length;
  const active = visits.filter(v => v.stop.active).length;
  $("summary").textContent = absence
    ? `${visits.length - route.stops.length} covered · ${route.stops.length} uncovered · ${locked} locked`
    : `${visits.length} visits · ${active} in progress · ${locked} locked`;
  makeMap();
  makeSchedule();
  showImpact(route);
  // Keep the inspected stop when adjusting a delay on the same route.
  const adjusting = route && previous?.route.tech === route.tech && !original.includes(previous.route);
  const first = route ? visits.findIndex(v => v.route === route) : 0;
  select(adjusting ? current : first);
  drawPaths();
}

let minutes = 5;
function showOverrun(extra) {
  const input = $("minutes");
  if (!Number.isInteger(extra) || extra < 1 || extra > overruns.length) {
    input.setAttribute("aria-invalid", "true");
    $("error").textContent = `Enter 1–${overruns.length} whole minutes. Still showing a ${minutes}-minute overrun.`;
    return;
  }
  minutes = extra;
  const route = overruns[extra - 1];
  const stop = route.stops.find(s => s.active);
  if (input.valueAsNumber !== extra) input.value = extra;
  $("less").setAttribute("aria-disabled", extra === 1);
  $("more").setAttribute("aria-disabled", extra === overruns.length);
  $("finish").textContent = `Tech ${route.tech} · ${stop.site} finish ${clock(stop.planned[1])} → ${clock(stop.finish)}`;
  show(route);
}

function reset() {
  $("absent").selectedIndex = 0;
  minutes = 5;
  $("minutes").value = minutes;
  show();
}

for (const route of absences) {
  add($("absent"), "option", "", "Tech " + route.tech).value = route.tech;
}
$("absence").onclick = () => $("absence-controls").hidden ? show(absences[$("absent").selectedIndex]) : reset();
$("absent").onchange = () => show(absences[$("absent").selectedIndex]);
$("overrun").onclick = () => $("overrun-controls").hidden ? showOverrun(minutes) : reset();
$("minutes").max = overruns.length;
$("minutes").oninput = event => showOverrun(event.target.valueAsNumber);
$("less").onclick = () => showOverrun(Math.max(1, minutes - 1));
$("more").onclick = () => showOverrun(Math.min(overruns.length, minutes + 1));
$("reset").onclick = () => {
  if ($("reset").getAttribute("aria-disabled") === "false") reset();
};
$("now").textContent = clock(now);
$("prev").onclick = () => select(current - 1);
$("next").onclick = () => select(current + 1);
function showSelected(container) {
  const button = $(container).querySelector('[aria-pressed="true"]');
  button.focus({preventScroll: true});
  button.scrollIntoView({block: "center"});
}
$("to-map").onclick = () => showSelected("map");
$("to-schedule").onclick = () => showSelected("rows");
reset();
new ResizeObserver(drawPaths).observe($("map"));
new ResizeObserver(checkWidth).observe($("rows"));
