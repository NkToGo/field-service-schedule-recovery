"""Check both ways of selecting a visit at desktop and phone widths."""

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
    const buttons = all('[aria-pressed="true"]');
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
  document.body.textContent = "Board passed";
} catch (error) {
  document.body.textContent = String(error);
}
</script>
"""


if __name__ == "__main__":
    check_page("board", CHECK, sizes=("1280,920", "390,844"))
