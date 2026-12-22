"use strict";

const $ = id => document.getElementById(id);
const cases = JSON.parse($("data").textContent);
const clock = t => String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
const period = ([a, b]) => clock(a) + "–" + clock(b);
const slider = $("delay");
let visit, frame, selected, axisStart, axisEnd;

function item(parent, tag, className, text) {
  const el = document.createElement(tag);
  el.className = className;
  if (text !== undefined) el.textContent = text;
  parent.append(el);
  return el;
}

function position(time) {
  return 100 * (time - axisStart) / (axisEnd - axisStart);
}

function span(track, kind, from, to, label) {
  const left = Math.max(from, axisStart);
  const right = Math.min(to, axisEnd);
  if (right <= left) return;
  const el = item(track, "span", kind, label);
  el.style.left = position(left) + "%";
  el.style.width = (position(right) - position(left)) + "%";
}

function mark(track, kind, time) {
  if (time >= axisStart && time <= axisEnd) {
    item(track, "i", kind).style.left = position(time) + "%";
  }
}

function drawTrack(track, tech, trip) {
  track.replaceChildren();
  span(track, "shade", ...visit.window);
  for (const free of tech.free) span(track, "available", ...free);
  if (trip) {
    const {depart, arrive, start, finish, back} = trip;
    span(track, "bar drive", depart, arrive);
    span(track, "bar wait", arrive, start);
    span(track, "bar service", start, finish);
    span(track, "bar drive", finish, back);
    span(track, "bar over", finish - trip.customer_late, finish);
    span(track, "bar over", back - Math.max(trip.overtime, trip.past_availability), back);
    // Keep the label on the service segment, clear of the shift marker.
    span(track, "bar label", start, Math.min(tech.shift[1], finish), visit.duration + " min");
  }
  mark(track, "shift", tech.shift[1]);
  mark(track, "departure", frame.time);
}

function showDetails() {
  const tech = visit.staff.find(t => t.id === selected);
  const row = frame.rows[selected];
  const {trip, latest} = row;
  const details = $("details");
  details.replaceChildren();
  const title = item(details, "div", "title");
  item(title, "h2", "", "Tech " + selected);
  item(title, "span", "badge " + statusClass(row), row.verdict);
  item(details, "p", "note " + statusClass(row), row.note);
  if (trip) {
    item(details, "h3", "", latest === null ? "Attempted trip" : "Earliest trip");
    const route = item(details, "ol", "route");
    for (const [label, kind, a, b] of [
      ["Drive out", "drive", trip.depart, trip.arrive],
      ["Wait", "wait", trip.arrive, trip.start],
      ["Service", "service", trip.start, trip.finish],
      ["Drive back", "drive", trip.finish, trip.back],
    ]) {
      if (a === b) continue;
      const step = item(route, "li", kind);
      item(step, "span", "", label);
      item(step, "small", "", period([a, b]));
      item(step, "b", "", (b - a) + " min");
    }
  }
  const facts = item(details, "dl", "");
  for (const [key, value] of [
    ["Shift", period(tech.shift)], ["Available", tech.free.map(period).join(", ") || "No free time"],
    ["Skills", tech.skills.join(", ") || "None"],
  ]) {
    item(facts, "dt", "", key);
    item(facts, "dd", "", value);
  }
  item(details, "button", "back", "Back to timeline").onclick = () => {
    document.querySelector('[aria-pressed="true"]').focus();
    $("outcome").scrollIntoView({block: "start"});
  };
}

function statusClass(row) {
  return row.latest !== null ? "fit" : row.trip ? "conflict" : "out";
}

function setTime(delay) {
  slider.value = delay;
  frame = visit.frames[slider.valueAsNumber];
  $("current").value = clock(frame.time);
  slider.setAttribute("aria-valuetext", clock(frame.time));
  slider.style.setProperty("--progress", (100 * slider.value / slider.max) + "%");
  $("minus").disabled = delay === 0;
  $("plus").disabled = delay === Number(slider.max);
  $("outcome").textContent = ["No replacement fits", "1 technician fits"][frame.count]
    ?? frame.count + " technicians fit";
  $("outcome").classList.toggle("none", !frame.count);
  for (const tech of visit.staff) {
    const button = $("tech-" + tech.id);
    const row = frame.rows[tech.id];
    drawTrack(button.querySelector(".track"), tech, row.trip);
    const result = button.querySelector(".result");
    result.replaceChildren();
    item(result, "span", statusClass(row), row.verdict);
    if (row.trip) item(result, "small", "", "Back " + clock(row.trip.back));
  }
  showDetails();
}

function choose(tech) {
  selected = tech.id;
  for (const t of visit.staff) $("tech-" + t.id).setAttribute("aria-pressed", t.id === selected);
  showDetails();
  if (getComputedStyle(document.querySelector(".back")).display !== "none") {
    $("details").focus();
    $("details").scrollIntoView({block: "start"});
  }
}

function loadCase(index) {
  visit = cases[index];
  selected = visit.nearest;
  $("duration").textContent = visit.duration + " min visit";
  $("customer").textContent = "Customer " + period(visit.window);
  $("skill").textContent = "Skill · " + visit.skill;
  $("source").hidden = index === 0;
  const first = visit.frames[0].time;
  const last = visit.frames.at(-1);
  slider.max = visit.frames.length - 1;
  $("minTime").textContent = clock(first);
  $("maxTime").textContent = clock(last.time);
  $("last").querySelector("span").textContent = "Last departure " + clock(visit.last);
  $("last").onclick = () => setTime(visit.last - first);

  // Keep the ruler fixed while scrubbing, including the longest rejected return.
  const end = Math.max(...visit.frames.flatMap(f => Object.values(f.rows).map(r => r.trip?.back ?? 0)));
  const step = end - first > 150 ? 60 : 30;
  axisStart = Math.floor(first / step) * step;
  axisEnd = Math.ceil(end / step) * step;
  $("ticks").replaceChildren();
  for (let t = axisStart; t <= axisEnd; t += step) {
    item($("ticks"), "span", "", clock(t)).style.left = position(t) + "%";
  }
  $("band").replaceChildren();
  span($("band"), "shade", ...visit.window, period(visit.window));
  $("roster").replaceChildren();
  for (const tech of visit.staff) {
    const button = item($("roster"), "button", "grid candidate");
    button.id = "tech-" + tech.id;
    button.setAttribute("aria-controls", "details");
    button.setAttribute("aria-pressed", tech.id === selected);
    button.onclick = () => choose(tech);
    const label = item(button, "span", "name");
    item(label, "b", "", "Tech " + tech.id);
    item(label, "small", "", tech.id === visit.nearest ? "Nearest qualified" : tech.drive + " min out");
    item(button, "span", "track").setAttribute("aria-hidden", "true");
    item(button, "span", "result");
  }
  setTime(0);
}

cases.forEach((c, i) => {
  const label = item($("cases"), "label", "");
  const choice = item(label, "input", "sr");
  choice.type = "radio";
  choice.name = "visit";
  choice.checked = i === 0;
  choice.onchange = () => loadCase(i);
  item(label, "span", "", c.name);
});
slider.oninput = () => setTime(slider.valueAsNumber);
$("minus").onclick = () => setTime(slider.valueAsNumber - 1);
$("plus").onclick = () => setTime(slider.valueAsNumber + 1);
$("resetButton").onclick = () => setTime(0);
$("helpButton").onclick = () => document.querySelector("dialog").showModal();
loadCase(0);
