"use strict";

const $ = id => document.getElementById(id);
const examples = JSON.parse($("data").textContent);
let now, depot, original, absences, overruns, start;
let disruption, preview;
const receipts = new Map();
const approved = () => preview && (preview === examples.record?.plan || receipts.get(disruption)?.option === preview);
const changeLabel = () => approved() ? "Approved" : "Proposed";
const clock = t => String(Math.floor(t / 60) % 24).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0")
  + (t >= 1440 ? " +1d" : "");
const range = (start, end) => clock(start % 1440) + "–" + clock(end);
const period = stop => stop.start === null ? range(...stop.planned) : range(stop.start, stop.finish);
const label = name => name[0].toUpperCase() + name.slice(1);
const color = route => "route-" + routes.indexOf(route);
let routes, visits, current, end;

const changeFor = stop => preview?.changes.find(c => c.visit === stop.id);
const assignment = a => `Tech ${a.technician} at ${clock(a.start)}`;
const timestamp = entry => entry.approved_at.replace("T", " ").replace("Z", " UTC");

function consequence(stop) {
  const change = changeFor(stop);
  if (change) return `${changeLabel()} · ${assignment(change.proposed)}`;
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
  if (changeFor(stop)) return approved() ? "approved" : "proposed";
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
    const atSite = visits.filter(v => v.stop.site === name);
    const sameTech = atSite.length > 1 && atSite.every(v => v.route === atSite[0].route);
    if (sameTech) title.append(" · " + atSite[0].route.tech);
    for (const {route, stop} of atSite) {
      const pin = visitButton(choices, "pin", route, stop);
      if (stop.active) add(pin, "i", "dot");
      pin.append(sameTech ? clock(stop.start) : route.tech);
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
    // On the narrow layout the direct Clinic return must pass left of Market.
    const bypass = from === "Clinic" && to === depot && paths.clientWidth <= 520;
    const bend = bypass ? 0.29 : (lane - (shared.length - 1) / 2) * (from < to ? 1 : -1) * 0.16;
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
  const shortest = Math.min(...visits.map(v => v.stop.planned[1] - v.stop.planned[0]));
  rows.style.setProperty("--track-width", (end - start) / shortest * (end >= 1440 ? 120 : 74) + "px");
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
      add(state, "span", "", route.stops.length ? route.stops.length + " uncovered" : "No visits");
    } else {
      add(state, "strong", "", route.location + (busy ? " · Active" : ""));
      const ready = (route.shift[0] > now ? "Starts " : "Ready ") + clock(route.ready);
      add(state, "span", "", route.stops.length ? ready : "No visits");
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
    if (!absent) drive(track, route.stops.at(-1)?.finish ?? route.ready, route.back);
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
  const change = changeFor(stop);
  const status = uncovered ? "Uncovered" : stop.active ? "In progress" : change ? changeLabel() : "Upcoming";
  const badge = add(head, "span", "badge", status);
  if (change && approved()) badge.classList.add("approved");
  if (stop.active) badge.classList.add("live");
  if (uncovered) badge.classList.add("warning");
  const service = add(detail, "div", "service");
  add(service, "strong", "", period(stop));
  if (uncovered) service.append("Planned");
  else service.append(stop.active ? `${stop.finish - now} min left` : `${stop.finish - stop.start} min`);

  if (!uncovered && severity(stop)) {
    const note = add(detail, "div", "effect " + severity(stop));
    add(note, "span", "", change ? "Original · " + assignment(change.before) : "Planned " + range(...stop.planned));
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
  const field = uncovered ? "Original technician" : change ? changeLabel() + " technician" : "Assigned to";
  fact(field, "Tech " + route.tech).className = "assigned";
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
  if (next && next.start > next.planned[0]) margin = (next.start - next.planned[0]) + (preview ? " min later" : " min late");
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
  for (const stop of route.stops) {
    const button = add(impact, "button", severity(stop));
    const title = add(button, "strong", "", stop.site);
    if (stop.locked) icon(title, "lock");
    add(title, "span", "", (stop.start === null ? "Planned " : "") + period(stop));
    icon(title, "forward");
    const effect = consequence(stop) || (stop.start === stop.arrive
      ? "On time · No time to spare" : `On time · ${stop.start - stop.arrive} min spare`);
    add(button, "span", "", effect);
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
}

function showComparison(route) {
  const findings = $("findings"), options = $("options");
  findings.replaceChildren();
  options.replaceChildren();
  $("recovery").hidden = !route;
  if (!route) return;
  const stops = original.flatMap(r => r.stops);
  const lookup = id => stops.find(s => s.id === id);
  const best = route.options[0];
  const total = stops.length;
  $("ranking").hidden = !best;
  $("coverage").className = !best || best.gaps.length ? "conflict" : "complete";
  if (!best) {
    $("coverage").textContent = "Blocked";
    add(findings, "strong", "", "These conflicts remain even with all flexible visits removed.");
    for (const issue of route.conflicts) {
      const visit = lookup(issue.visit);
      const name = visit ? `${visit.site} ${visit.id} locked at ${clock(visit.start)}` : "Depot return";
      add(findings, "div", "", `Tech ${issue.technician} · ${name} · ${issue.detail}`);
    }
    return;
  }
  $("coverage").textContent = `${total - best.gaps.length} of ${total} possible`;
  const second = route.options[1];
  if (second && best.changes.length < second.changes.length) {
    const saving = best.drive - second.drive;
    const reason = "Option 1 ranks first because it changes fewer visits.";
    findings.textContent = saving > 0 ? `${reason} Option 2 saves ${saving} min of driving.` : reason;
  }
  for (const gap of best.gaps) {
    const stop = lookup(gap.visit);
    add(findings, "strong", "", `${stop.site} ${stop.id} needs cover · ${gap.minutes} min · ${range(...stop.window)}`);
    for (const reason of gap.reasons) add(findings, "div", "", reason);
  }
  for (const [i, option] of route.options.entries()) {
    const button = add(options, "button", "option");
    const title = add(button, "strong", "", "Option " + (i + 1));
    add(title, "span", "");
    const count = option.changes.length;
    add(button, "span", "metrics", `${count} ${count === 1 ? "change" : "changes"} · ${option.shift} min shifted · ${option.drive} min driving`);
    for (const change of option.changes) {
      const stop = lookup(change.visit);
      const line = add(button, "span", "move");
      add(line, "b", "", stop.site + " " + stop.id);
      line.append(`${assignment(change.before)} → ${assignment(change.proposed)}`);
    }
    if (!count) add(button, "span", "move", option.gaps.length
      ? "Keep the covered visits as scheduled. The gap remains."
      : "Keep current technicians and start times.");
    button.onclick = () => showPlan(preview === option ? null : option);
  }
}

function canApprove() {
  return $("guide").hidden && preview?.choice && !receipts.has(disruption)
    && $("minutes").getAttribute("aria-invalid") !== "true"
    && !$("follow-up").querySelector("input:not(:checked)");
}

function showDecision(rank) {
  const receipt = receipts.get(disruption);
  const panel = $("decision"), title = $("decision-title"), note = $("decision-note");
  $("save-error").textContent = "";
  $("follow-up").replaceChildren();
  $("approve").hidden = true;
  panel.hidden = !preview && !receipt;
  panel.classList.toggle("approved", !!receipt);
  if (receipt) {
    const savedRank = disruption.options.indexOf(receipt.option) + 1;
    const gaps = receipt.option.gaps.map(g => g.visit);
    title.textContent = gaps.length
      ? `Partial approval · Option ${savedRank} · ${gaps.join(", ")} still needs cover`
      : `Option ${savedRank} approved`;
    const action = receipt.reused ? "Reused local decision" : "Saved locally";
    note.textContent = `${action} · ${timestamp(receipt)} · ${receipt.path}`;
    if (!approved()) add(note, "div", "", `Viewing ${preview ? "another preview" : "the forecast"}. Select Option ${savedRank} to see the saved plan.`);
  } else if (preview && !preview.choice) {
    title.textContent = "Preview only";
    note.textContent = "To approve and save a simulation on this computer, run ";
    add(note, "code", "", "python -m planner.board --local");
  } else if (preview) {
    title.textContent = preview.gaps.length ? "Approve covered visits only" : "Save this simulated plan";
    note.textContent = "Recheck the selected schedule and save it locally. A saved decision cannot be replaced.";
    for (const gap of preview.gaps) {
      const site = visits.find(v => v.stop.id === gap.visit).stop.site;
      const label = add($("follow-up"), "label", "");
      const box = add(label, "input", "");
      box.type = "checkbox";
      box.value = gap.visit;
      label.append(`Keep ${site} ${gap.visit} open for rescheduling.`);
      box.onchange = () => { $("approve").disabled = !canApprove(); };
    }
    $("approve").hidden = false;
    $("approve").textContent = "Approve option " + rank;
    $("approve").disabled = !canApprove();
  }
}

$("approve").onclick = async () => {
  if (!canApprove() || $("approve").disabled) return;
  const option = preview, route = disruption;
  const reschedule = [...$("follow-up").querySelectorAll("input:checked")].map(box => box.value);
  const controls = document.querySelectorAll("#example, #library, .toolbar, #options, #forecast, #follow-up");
  for (const control of controls) control.inert = true;
  $("approve").disabled = true;
  $("approve").textContent = "Checking and saving…";
  $("save-error").textContent = "";
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  let failure, conflict = false;
  try {
    const response = await fetch("/approve", {
      method: "POST", headers: {"Content-Type": "application/json"}, signal: controller.signal,
      body: JSON.stringify({choice: option.choice, reschedule}),
    });
    const result = await response.json();
    if (!response.ok && result.error) {
      failure = result.error;
      conflict = response.status === 409;
    } else {
      if (!response.ok || result.choice !== option.choice || !result.path || !result.approved_at) {
        throw Error("Unconfirmed decision");
      }
      receipts.set(route, {...result, option});
    }
  } catch {
    failure = "Save unconfirmed. Check that the local board is running and retry the same option.";
  } finally {
    clearTimeout(timeout);
    for (const control of controls) control.inert = false;
  }
  if (preview !== option || disruption !== route) return;
  if (approved()) {
    showPlan(option, visits[current].stop.id);
    $("decision").focus({preventScroll: true});
    $("decision").scrollIntoView({block: "nearest"});
    return;
  }
  $("save-error").textContent = failure;
  if (conflict) {
    $("decision").hidden = true;
    $("save-error").focus({preventScroll: true});
    $("save-error").scrollIntoView({block: "nearest"});
  } else {
    $("approve").disabled = !canApprove();
    $("approve").textContent = "Retry option " + (route.options.indexOf(option) + 1);
    $("approve").focus();
  }
};

function forecastRows(route) {
  return original.map(r => r.tech === route?.tech ? route : r);
}

function showPlan(option, preferred) {
  preview = option;
  const rank = option ? disruption.options.indexOf(option) + 1 : null;
  const name = "Option " + rank;
  let view = name + " preview";
  let map = option ? name + " map" : "Route map";
  if (approved()) {
    view = option.gaps.length ? "Partial approval" : "Approved plan";
    map = option.gaps.length ? "Partial plan" : "Approved map";
  }
  $("scenario-title").textContent = option ? "Scenario" : "Forecast";
  $("impact").hidden = !disruption || !!option;
  $("forecast").hidden = !option;
  for (const [i, button] of [...$("options").children].entries()) {
    const active = rank === i + 1;
    button.setAttribute("aria-pressed", active);
    const saved = receipts.get(disruption)?.option === disruption.options[i];
    const savedLabel = disruption.options[i].gaps.length ? "Partial" : "Approved";
    button.classList.toggle("saved", saved);
    button.querySelector("strong span").textContent = saved ? savedLabel : active ? "Previewing" : "Preview";
  }
  $("map-label").textContent = map;
  $("detail-title").textContent = option ? view : "Visit details";
  $("schedule-label").textContent = option ? view : disruption ? "Team forecast" : "Team schedule";
  const first = preferred ?? option?.changes[0]?.visit ?? disruption?.stops[0].id;
  drawDay(option?.routes ?? forecastRows(disruption), first);
  showDecision(rank);
  if (disruption) $("announcement").textContent = option
    ? view + ". " + $("options").children[rank - 1].innerText
    : $("impact").innerText + ". " + $("coverage").innerText + ". " + $("findings").innerText;
}

function drawDay(rows, first) {
  routes = rows;
  visits = routes.flatMap(r => r.stops.map(stop => ({route: r, stop})));
  const gaps = visits.filter(v => v.stop.start === null).length;
  const locked = visits.filter(v => v.stop.locked).length;
  const active = visits.filter(v => v.stop.active).length;
  $("summary").textContent = gaps
    ? `${visits.length - gaps} covered · ${gaps} uncovered · ${locked} locked`
    : `${visits.length} visits · ${active} in progress · ${locked} locked`;
  makeMap();
  makeSchedule();
  select(Math.max(0, visits.findIndex(v => v.stop.id === first)));
  drawPaths();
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
  // Keep the inspected stop when adjusting a delay on the same route.
  const selected = visits?.[current];
  const adjusting = overrun && !preview && selected?.route === disruption && disruption?.tech === route.tech;
  disruption = route;
  preview = null;
  showImpact(route);
  showComparison(route);
  showPlan(null, adjusting ? selected.stop.id : null);
}

let minutes = 5;
function showOverrun(extra) {
  const input = $("minutes");
  if (!Number.isInteger(extra) || extra < 1 || extra > overruns.length) {
    input.setAttribute("aria-invalid", "true");
    $("approve").disabled = true;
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

function setDay(day) {
  ({now, depot, routes: original} = day);
  start = Math.floor(Math.min(now, ...original.flatMap(r => r.stops.map(s => s.start))) / 60) * 60;
  $("now").textContent = clock(now);
}

function loadExample() {
  const day = examples[$("example").value];
  setDay(day);
  ({absences, overruns} = day);
  $("absent").replaceChildren();
  for (const route of absences) {
    add($("absent"), "option", "", "Tech " + route.tech).value = route.tech;
  }
  $("minutes").max = overruns.length;
  reset();
}
$("example").onchange = loadExample;
$("forecast").onclick = () => {
  const button = $("options").children[disruption.options.indexOf(preview)];
  showPlan(null);
  button.focus();
};
$("absence").onclick = () => $("absence-controls").hidden ? show(absences[$("absent").selectedIndex]) : reset();
$("absent").onchange = () => show(absences[$("absent").selectedIndex]);
$("overrun").onclick = () => $("overrun-controls").hidden ? showOverrun(minutes) : reset();
$("minutes").oninput = event => showOverrun(event.target.valueAsNumber);
$("less").onclick = () => showOverrun(Math.max(1, minutes - 1));
$("more").onclick = () => showOverrun(Math.min(overruns.length, minutes + 1));
$("reset").onclick = () => {
  if (disruption) {
    reset();
    $("absence").focus();
  }
};
$("prev").onclick = () => select(current - 1);
$("next").onclick = () => select(current + 1);
function showSelected(container) {
  const button = $(container).querySelector('[aria-pressed="true"]');
  button.focus({preventScroll: true});
  button.scrollIntoView({block: "center"});
}
$("to-map").onclick = () => showSelected("map");
$("to-schedule").onclick = () => showSelected("rows");

function incident(entry) {
  const name = entry.key.startsWith("team-day-") ? "Team day" : "Hall repair";
  const event = entry.overrun ? `${entry.site} finish ${entry.overrun[1]}` : `Tech ${entry.absent} absent`;
  return name + " · " + event;
}

function coverage(entry) {
  const gaps = entry.uncovered.length;
  const status = gaps ? `${gaps} uncovered` : `${entry.changed} changed`;
  return `${entry.count - gaps} of ${entry.count} covered · ${status}`;
}

function showHistory() {
  document.title = "Saved decisions · Field Service";
  $("archive-note").textContent = examples.error || (examples.history.length
    ? "Open a decision to compare the original day with the approved plan. Times of approval are in UTC."
    : "No saved decisions yet. Approve an option in the local simulation to see it here.");
  for (const entry of examples.history) {
    const row = add($("records"), entry.error ? "div" : "a", "record");
    const title = add(row, "div", "");
    if (entry.error) {
      add(title, "strong", "warning", entry.key + ".json");
      add(title, "span", "", entry.error);
      continue;
    }
    row.href = "/saved/" + entry.key;
    add(title, "strong", "", incident(entry));
    add(title, "span", "", timestamp(entry));
    add(row, "span", entry.uncovered.length ? "warning" : "complete", coverage(entry));
    add(row, "b", "", "Open →");
  }
}

function showRecord(entry) {
  document.title = (entry.error ? "Decision unavailable" : incident(entry)) + " · Saved decision";
  $("all-decisions").hidden = false;
  if (entry.error) {
    $("archive-title").textContent = "Decision unavailable";
    $("archive-note").textContent = entry.key + ".json · " + entry.error;
    return;
  }
  setDay(entry.original);
  $("archive-title").textContent = incident(entry);
  $("archive-note").textContent = `Saved decision · Approved ${timestamp(entry)} · local/board/${entry.key}.json`;
  $("review").hidden = false;
  $("record-status").textContent = (entry.uncovered.length ? "Partial approval · " : "") + coverage(entry);
  if (entry.uncovered.length) $("record-status").classList.add("warning");
  const stops = original.flatMap(r => r.stops);
  const first = entry.uncovered[0] ?? entry.plan.changes[0]?.visit ?? entry.overrun?.[0];
  function compare(after) {
    const selected = visits ? visits[current].stop.id : first;
    preview = after ? entry.plan : null;
    $("before").setAttribute("aria-pressed", !after);
    $("after").setAttribute("aria-pressed", after);
    const title = after ? (entry.uncovered.length ? "Partial approval" : "Approved plan") : "Original day";
    $("map-label").textContent = after ? "Saved map" : "Original map";
    $("detail-title").textContent = $("schedule-label").textContent = title;
    drawDay(after ? preview.routes : original, selected);
    $("review-status").textContent = title + " · " + $("summary").textContent;
  }
  $("before").onclick = () => compare(false);
  $("after").onclick = () => compare(true);
  compare(true);
  function difference(id, message) {
    const stop = stops.find(s => s.id === id);
    const button = add($("differences"), "button", "");
    add(button, "strong", "", stop.site + " " + id);
    add(button, "span", "", message);
    button.onclick = () => inspect(button, visits.find(v => v.stop.id === id).stop);
  }
  if (entry.overrun) {
    const [id, finish] = entry.overrun;
    const planned = stops.find(s => s.id === id).finish;
    difference(id, `Finish ${clock(planned)} → ${finish}`);
  }
  for (const change of entry.plan.changes) {
    difference(change.visit, assignment(change.before) + " → " + assignment(change.proposed));
  }
  for (const id of entry.uncovered) difference(id, "Uncovered · Needs rescheduling");
}

function startBoard() {
  const archive = examples.history || examples.record;
  document.querySelector(".archive").hidden = !archive;
  document.querySelector(".scenario").hidden = !!archive;
  $("example").hidden = !!archive;
  if (examples.record) showRecord(examples.record);
  else if (examples.history) showHistory();
  else {
    for (const option of $("example").options) {
      if (!examples[option.value]) {
        option.disabled = true;
        $("example-error").hidden = false;
        $("example-error").textContent += `${option.text} could not load. Check the example and restart. `;
      }
    }
    const available = [...$("example").options].find(o => !o.disabled);
    if (available) {
      $("example").value = available.value;
      loadExample();
    } else document.querySelector(".scenario").hidden = true;
  }
  if (routes) {
    new ResizeObserver(drawPaths).observe($("map"));
    new ResizeObserver(checkWidth).observe($("rows"));
  } else {
    for (const node of document.querySelectorAll(".map, .details, .schedule, .time")) node.hidden = true;
  }
}
startBoard();
