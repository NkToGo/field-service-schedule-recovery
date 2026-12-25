"use strict";

const $ = id => document.getElementById(id);
const {now, depot, routes} = JSON.parse($("data").textContent);
const visits = routes.flatMap(route => route.stops.map(stop => ({route, stop})));
const clock = t => String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
const range = (start, end) => clock(start) + "–" + clock(end);
const label = name => name[0].toUpperCase() + name.slice(1);
const color = route => "route-" + routes.indexOf(route);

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

function visitButton(parent, kind, route, stop) {
  const button = add(parent, "button", kind + " " + color(route));
  const status = stop.active ? "in progress, locked" : stop.locked ? "locked" : "flexible";
  const time = range(stop.start, stop.finish);
  button.dataset.visit = stop.id;
  button.title = `${stop.site} · ${stop.id} · Tech ${route.tech} · ${time} · ${status}`;
  button.setAttribute("aria-label", button.title);
  button.onclick = () => {
    select(visits.findIndex(entry => entry.stop === stop));
    const inspector = $("inspector");
    inspector.scrollIntoView({block: "nearest"});
    // Keep focus on the visit unless revealing its details moved it off screen.
    const bounds = button.getBoundingClientRect();
    if (bounds.top < 0 || bounds.bottom > innerHeight) inspector.focus({preventScroll: true});
  };
  return button;
}

// Only the positions are illustrative. Connect sites in the planner's route order.
const sites = new Map();
function makeMap() {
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
    key.append("Tech " + route.tech);
  }
  drawPaths();
  new ResizeObserver(drawPaths).observe($("map"));
}

function drawPaths() {
  const paths = $("paths");
  paths.replaceChildren();
  const defs = svg(paths, "defs", {});
  const lanes = [];
  for (const route of routes) {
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

const start = Math.floor(Math.min(now, ...visits.map(v => v.stop.start)) / 60) * 60;
const end = Math.ceil(Math.max(...routes.map(r => r.back)) / 30) * 30;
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
    const busy = route.stops.some(s => s.active);
    add(state, "strong", "", route.location + (busy ? " · Active" : ""));
    add(state, "span", "", (route.shift[0] > now ? "Starts " : "Ready ") + clock(route.ready));
    const track = add(row, "div", "track");
    track.dataset.now = clock(now);
    if (route.shift[0] > start) interval(add(track, "i", "off"), start, route.shift[0]);
    if (route.shift[1] < end) interval(add(track, "i", "off"), route.shift[1], end);
    for (const stop of route.stops) {
      drive(track, stop.depart, stop.arrive);
      const bar = visitButton(track, "bar", route, stop);
      interval(bar, stop.start, stop.finish);
      const title = add(bar, "strong", "");
      if (stop.locked) icon(title, "lock");
      title.append(stop.site);
      add(bar, "span", "", range(stop.start, stop.finish));
      if (stop.active) bar.classList.add("active");
    }
    drive(track, route.stops.at(-1).finish, route.back);
    const shift = add(row, "div", "shift");
    add(shift, "strong", "", range(...route.shift));
    add(shift, "span", "", "Back " + clock(route.back));
  }
}

let current = 0;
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
  const badge = add(head, "span", "badge", stop.active ? "In progress" : "Upcoming");
  if (stop.active) badge.classList.add("live");
  const service = add(detail, "div", "service");
  add(service, "strong", "", range(stop.start, stop.finish));
  service.append(stop.active ? `${stop.finish - now} min left` : `${stop.finish - stop.start} min`);

  const facts = add(detail, "dl", "");
  function fact(name, text) {
    add(facts, "dt", "", name);
    return add(facts, "dd", "", text);
  }
  fact("Customer window", range(...stop.window));
  fact("Required skill", label(stop.skill));
  const lock = fact("Commitment", "");
  if (stop.locked) icon(lock, "lock");
  lock.append(stop.locked ? "Locked" : "Flexible");
  fact("Assigned to", "Tech " + route.tech).className = "assigned";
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
  add(follow, "span", "", `${drive} min drive · ${spare} min ${next ? "before service" : "to shift end"}`);
}

$("now").textContent = clock(now);
$("summary").textContent = `${visits.length} visits · ${visits.filter(v => v.stop.active).length} in progress · ${visits.filter(v => v.stop.locked).length} locked`;
$("prev").onclick = () => select(current - 1);
$("next").onclick = () => select(current + 1);
function showSelected(container) {
  const button = $(container).querySelector('[aria-pressed="true"]');
  button.focus({preventScroll: true});
  button.scrollIntoView({block: "center"});
}
$("to-map").onclick = () => showSelected("map");
$("to-schedule").onclick = () => showSelected("rows");
makeMap();
makeSchedule();
select(0);
