"""Exercise the schedule and one-disruption forecasts at desktop and phone widths."""

from check_page import check_page

CHECK = """
<script>
try {
  const all = selector => [...document.querySelectorAll(selector)];
  const get = selector => document.querySelector(selector);
  function expect(condition, message) {
    if (!condition) throw Error(message);
  }
  function selected(id) {
    const buttons = all('[data-visit][aria-pressed="true"]');
    expect(buttons.length === 2 && buttons.every(b => b.dataset.visit === id), id + " selection");
    expect(get(".code").textContent === id, id + " details");
  }
  const data = JSON.parse(get("#data").textContent);
  const mobile = innerWidth <= 630;
  expect(document.documentElement.scrollWidth <= innerWidth, "Horizontal overflow");
  expect(get("#now").textContent === "12:40" && all(".bar").length === 6, "Team snapshot");
  selected("V101");
  expect(get(".service").textContent.includes("15 min left"), "Active service");
  expect(get(".follow").textContent.includes("5 min before service"), "Clinic margin");
  expect(all(".pin").length === 6 && all(".site").length === 5, "Shared locations");
  const boxes = all(".site").map(site => site.getBoundingClientRect());
  boxes.forEach((a, i) => {
    for (const b of boxes.slice(i + 1)) {
      expect(a.right < b.left || b.right < a.left || a.bottom < b.top || b.bottom < a.top,
             "Overlapping sites");
    }
  });
  const time = t => String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
  for (const [i, route] of data.routes.entries()) {
    const row = all(".technician")[i];
    expect(row.textContent.includes("Back " + time(route.back)), "Return " + route.tech);
    const legs = all('#paths > path[data-tech="' + route.tech + '"]');
    const sites = [route.location, ...route.stops.map(s => s.site), data.depot];
    const expected = sites.slice(1).map((to, j) => [sites[j], to]).filter(([a,b]) => a !== b);
    expect(legs.length === expected.length, "Leg count " + route.tech);
    legs.forEach((leg, j) => {
      expect(leg.dataset.from === expected[j][0] && leg.dataset.to === expected[j][1]
             && leg.getTotalLength() > 0, "Leg " + route.tech + " " + j);
    });
    for (const stop of route.stops) {
      const match = '[data-visit="' + stop.id + '"]';
      const pin = get(".pin" + match), bar = row.querySelector(".bar" + match);
      expect(pin.closest(".site").dataset.site === stop.site, "Site " + stop.id);
      expect(bar.textContent.includes(time(stop.start) + "–" + time(stop.finish)), "Time " + stop.id);
      for (const button of [pin, bar]) {
        expect(button.offsetWidth && button.getAttribute("aria-label").includes(stop.id), stop.id);
        expect(Boolean(button.querySelector('use[href="#lock"]')) === stop.locked, "Lock " + stop.id);
        button.focus();
        button.click();
        selected(stop.id);
        expect(get(".assigned").textContent === "Tech " + route.tech, "Assignment " + stop.id);
        expect(get("h3").textContent === stop.site, "Selected site " + stop.id);
        expect(get(".badge").textContent === (stop.active ? "In progress" : "Upcoming"), "Status " + stop.id);
        expect(get("dl").textContent.includes(stop.locked ? "Locked" : "Flexible"), "Lock detail");
        get("#next").click();
      }
      if (!mobile) {
        const track = bar.parentElement.getBoundingClientRect(), box = bar.getBoundingClientRect();
        const at = t => track.left + track.width * (t - 720) / 210;
        expect(Math.abs(box.left - at(stop.start)) < 1 && Math.abs(box.right - at(stop.finish)) < 1,
               "Time scale " + stop.id);
      }
    }
  }
  selected("V101");
  get("#prev").click();
  selected("V301");
  if (mobile) {
    for (const [id, kind] of [["#to-map", ".pin"], ["#to-schedule", ".bar"]]) {
      expect(get(id).offsetWidth, "Missing navigation " + id);
      get(id).click();
      expect(document.activeElement.matches(kind + '[data-visit="V301"]'), "Focus " + id);
    }
  }

  const click = selector => get(selector).click();
  function change(selector, value, event) {
    const input = get(selector);
    input.value = value;
    input.dispatchEvent(new Event(event));
  }
  function contains(selector, value) {
    expect(get(selector).innerText.includes(value), selector + " should show " + value);
  }
  const delay = value => change("#minutes", value, "input");
  click("#absence");
  selected("V201");
  expect(all("#absent option").map(o => o.value).join() === "27,38", "Eligible absences");
  expect(all(".bar.uncovered").length === 2 && all(".pin.uncovered").length === 2, "Uncovered work");
  expect(!get('#paths > path[data-tech="27"]') && !get(".absent .drive"), "Invented route");
  contains(".absent .shift", "No return");
  contains("#impact", "2 visits need cover");
  click("#impact button:nth-child(2)");
  selected("V202");
  contains("#detail", "Lock conflict");
  contains(".service", "14:15–14:45");
  contains(".service", "Planned");
  change("#absent", 38, "change");
  selected("V301");
  expect(all(".bar.uncovered").length === 1 && get('#paths > path[data-tech="27"]')
         && !get('#paths > path[data-tech="38"]'), "Switch absent technician");
  contains("#detail", "Flexible");

  click("#overrun");
  selected("V101");
  expect(!get(".uncovered") && all("#paths > path").length === 8, "Absence leaked into overrun");
  contains("#finish", "13:00");
  contains("#impact button:nth-child(2)", "On time");
  expect(!get("#impact .conflict"), "False conflict at five minutes");
  click("#more");
  contains("#finish", "13:01");
  contains("#impact", "Lock missed by 1 min");
  click('.pin[data-visit="V102"]');
  selected("V102");
  contains(".effect", "Planned 13:15–13:45");
  contains(".service", "13:16–13:46");
  expect(!get("#impact").textContent.includes("past window"), "Invented window conflict");
  click("#less");
  selected("V102");
  expect(!get(".effect"), "Stale delay");
  delay(30);
  contains(".effect", "Lock missed by 25 min");
  contains(".effect", "10 min past window");
  contains('.bar[data-visit="V103"]', "14:20–15:05");
  contains("#impact", "20 min late");
  contains("#impact", "5 min past shift end");
  contains(".shift", "Back 15:20");
  click('.bar[data-visit="V103"]');
  contains(".follow", "5 min past shift end");
  for (const invalid of ["", "0", "-1", "3.5", "665"]) {
    delay(invalid);
    expect(get("#minutes").getAttribute("aria-invalid") === "true", "Invalid input " + invalid);
    contains("#error", "30-minute overrun");
    contains("#finish", "13:25");
  }
  delay(664);
  contains("#finish", "23:59");
  contains("#impact", "01:54 +1d");
  expect(!get("#error").textContent && document.documentElement.scrollWidth <= innerWidth, "Late finish");
  click("#absence");
  expect(!get(".overtime"), "Overrun leaked into absence");
  click("#reset");
  selected("V101");
  expect(!get(".uncovered") && !get(".effect") && get("#impact").hidden, "Reset forecast");
  expect(all("#paths > path").length === 8 && !get(".modes [aria-pressed=true]"), "Reset routes");
  contains(".service", "12:15–12:55");
  contains(".shift", "Back 15:00");
  document.body.textContent = "Board passed";
} catch (error) {
  document.body.textContent = String(error);
}
</script>
"""


if __name__ == "__main__":
    check_page("board", CHECK, sizes=("1280,920", "390,844"))
