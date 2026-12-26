"""Exercise forecasts and recovery previews at desktop and phone widths."""

import shutil
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from check_page import check_page, check_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planner import board
from planner.day.decision import reopen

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
  const data = JSON.parse(get("#data").textContent)["team-day"];
  const mobile = innerWidth <= 630;
  expect(!get("#library"), "Standalone page must not link to local records");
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
  contains("#coverage", "Blocked");
  contains("#findings", "Mill V202 locked at 14:15");
  expect(!get(".option"), "Cannot move a locked appointment");
  change("#absent", 38, "change");
  selected("V301");
  expect(all(".bar.uncovered").length === 1 && get('#paths > path[data-tech="27"]')
         && !get('#paths > path[data-tech="38"]'), "Switch absent technician");
  contains("#detail", "Flexible");
  contains("#coverage", "5 of 6 possible");
  contains("#findings", "Market V301 needs cover");
  contains("#findings", "Locked at Clinic");
  contains("#findings", "Missing motor skill");
  click(".option");
  selected("V301");
  contains("#summary", "1 uncovered");
  expect(get("#impact").hidden && get(".bar.uncovered"), "Partial preview must retain the gap");

  click("#overrun");
  selected("V101");
  expect(!get(".uncovered") && all("#paths > path").length === 8, "Absence leaked into overrun");
  contains("#finish", "13:00");
  contains("#impact button:nth-child(2)", "On time");
  expect(!get("#impact .conflict"), "False conflict at five minutes");
  expect(all(".option").length === 2, "Two ways to cover Market");
  click(".option:nth-child(2)");
  selected("V103");
  contains(".assigned", "Tech 38");
  contains('.site[data-site="Market"] strong', "Market · 38");
  expect(all('.site[data-site="Market"] .pin').map(p => p.textContent).join() === "13:20,14:00",
         "Distinguish both visits to Market");
  expect(get('#paths > path[data-from="Clinic"][data-to="Depot"]'), "Direct return from Clinic");
  click("#more");
  contains("#finish", "13:01");
  contains("#impact", "Lock missed by 1 min");
  contains("#findings", "earliest arrival 13:16");
  expect(!get(".option") && get("#forecast").hidden && !get('[data-impact="proposed"]'), "Stale plan");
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

  change("#example", "hall-repair", "change");
  expect(get("#recovery").hidden && all(".bar").length === 4, "Original Hall day");
  click("#absence");
  selected("P1");
  contains(".badge", "Uncovered");
  contains("#coverage", "4 of 4 possible");
  contains("#findings", "Option 2 saves 5 min of driving");
  contains(".option", "1 change · 10 min shifted · 70 min driving");
  contains(".option:nth-child(2)", "2 changes · 5 min shifted · 65 min driving");
  click(".option");
  selected("P1");
  contains("#map-label", "Option 1 map");
  contains("#decision", "Preview only");
  expect(get("#approve").hidden, "Standalone previews cannot save");
  contains(".effect", "Original · Tech 11 at 13:00");
  contains(".effect", "Proposed · Tech 33 at 13:10");
  contains(".technician.absent", "No visits");
  expect(!get(".uncovered") && !get('#paths > path[data-tech="11"]'), "Hall covered");
  expect(get('#paths > path[data-tech="33"][data-from="Hall"][data-to="Gate"]'), "Gate connection");
  click(".option:nth-child(2)");
  selected("P1");
  contains(".option[aria-pressed=true]", "Option 2");
  contains("#schedule-label", "Option 2 preview");
  contains(".effect", "Proposed · Tech 22 at 13:00");
  expect(all('.bar[data-impact="proposed"]').length === 2 &&
         all('.pin[data-impact="proposed"]').length === 2, "Hall and Pool moves");
  contains('.bar[data-visit="P2"]', "12:20–12:50");
  contains('.bar[data-visit="P4"]', "14:00");
  click('.pin[data-visit="P3"]');
  selected("P3");
  contains(".effect", "Original · Tech 22 at 13:40");
  contains(".effect", "Proposed · Tech 22 at 13:45");
  contains(".follow", "14:25");
  expect(document.documentElement.scrollWidth <= innerWidth, "Preview overflow");
  click("#forecast");
  selected("P1");
  contains(".badge", "Uncovered");
  expect(document.activeElement === get(".option:nth-child(2)") && !get(".option[aria-pressed=true]"),
         "Restore focus and leave preview");
  change("#absent", 33, "change");
  contains("#findings", "Gate P4 locked at 14:00");
  click("#overrun");
  expect(all(".option").length === 3, "Three Shop overrun options");
  click(".option:nth-child(3)");
  contains('.bar[data-visit="P2"]', "12:20–12:55");
  contains('.bar[data-visit="P3"]', "13:50");
  delay(51);
  contains("#coverage", "Blocked");
  contains("#findings", "Shop P2");
  change("#example", "team-day", "change");
  selected("V101");
  expect(get("#recovery").hidden && get("#impact").hidden && all(".pin").length === 6, "Reset example");
  const choose = n => click("#guide-choices button:nth-child(" + n + ")");
  function guided(step) {
    contains("#guide-progress", step + " of 3");
    expect(document.activeElement === get("#guide-title"), "Focus on walkthrough question");
    expect(!get(".scenario").offsetWidth && get("#example").disabled, "Simulation still active");
    expect(document.documentElement.scrollWidth <= innerWidth, "Walkthrough overflow");
  }
  click("#start-guide");
  guided(1);
  expect(get("#guide-next").disabled, "Need a choice");
  choose(1);
  selected("V102");
  contains("#guide-result", "On time");
  contains(".service", "13:15");
  choose(2);
  contains("#guide-result", "Blocked");
  contains(".service", "13:16");
  contains(".effect", "Lock missed by 1 min");
  click("#guide-next");
  guided(2);
  selected("P1");
  choose(1);
  contains(".assigned", "Tech 33");
  contains("#guide-result", "70 min driving");
  choose(2);
  contains(".assigned", "Tech 22");
  contains("#guide-result", "65 min driving");
  contains('.bar[data-visit="P3"]', "13:45");
  click("#guide-next");
  guided(3);
  choose(2);
  selected("V103");
  contains("#guide-result", "V103 stays covered");
  choose(1);
  selected("V301");
  contains(".badge", "Uncovered");
  contains("#guide-result", "Missing motor skill");
  click("#guide-back");
  guided(2);
  contains("#guide-choices [aria-pressed=true]", "Tech 22");
  click("#guide-next");
  selected("V301");
  click("#guide-next");
  contains("#recorded", "Recorded AI comparison");
  contains(".guide-nav", "No AI runs here");
  expect(all("#guide-choices button").length === 3, "Three cases to review");
  choose(1);
  selected("V102");
  expect(get("#minutes").value === "6" && get("#guide").hidden, "Restore chosen overrun");
  contains("#coverage", "Blocked");
  click("#reset");
  click('.pin[data-visit="V202"]');
  click("#start-guide");
  click("#exit-guide");
  selected("V202");
  expect(document.activeElement === get("#start-guide") && !get("#example").disabled, "Exit walkthrough");
  document.body.textContent = "Board passed";
} catch (error) {
  document.body.textContent = String(error);
}
</script>
"""


APPROVAL = """
<script type="module">
try {
  const get = selector => document.querySelector(selector);
  const click = selector => get(selector).click();
  function expect(condition, message) {
    if (!condition) throw Error(message);
  }
  function contains(selector, value) {
    expect(get(selector).innerText.includes(value), selector + " should show " + value);
  }
  function choose(selector, value) {
    get(selector).value = value;
    get(selector).dispatchEvent(new Event("change"));
  }
  click("#absence");
  expect(get("#approve").hidden, "Cannot approve a blocked day");
  choose("#absent", "38");
  click(".option");
  expect(get("#approve").disabled, "Must acknowledge uncovered work");
  click("#follow-up input");
  click("#forecast");
  click(".option");
  expect(get("#approve").disabled, "Old acknowledgment");
  click("#follow-up input");
  await get("#approve").onclick();
  contains("#decision-title", "Partial approval");
  contains("#decision", "V301 still needs cover");
  contains(".badge", "Uncovered");
  contains("#summary", "1 uncovered");

  choose("#example", "hall-repair");
  click("#absence");
  expect(get("#approve").hidden, "Forecast must not submit");
  click(".option:nth-child(2)");
  contains(".badge", "Proposed");
  const saving = get("#approve").onclick();
  expect(get("#approve").disabled && get("#options").inert && get("#library").inert,
         "Choice changed while saving");
  await saving;
  contains("#decision-title", "Option 2 approved");
  contains("#decision-note", "hall-repair-absent-11.json");
  expect(document.activeElement === get("#decision"), "Receipt focus");
  contains("#schedule-label", "Approved plan");
  contains(".effect", "Approved · Tech 22 at 13:00");
  click('.pin[data-visit="P3"][data-impact="approved"]');
  contains(".effect", "Approved · Tech 22 at 13:45");
  expect(document.querySelectorAll('.bar[data-impact="approved"]').length === 2, "Two approved visits");
  click("#forecast");
  contains(".badge", "Uncovered");
  click(".option");
  contains(".badge", "Proposed");
  expect(get("#approve").hidden, "Cannot replace a saved plan");
  click(".saved");
  contains(".badge", "Approved");
  click("#reset");
  click("#start-guide");
  click("#guide-choices button");
  click("#guide-next");
  click("#guide-choices button:nth-child(2)");
  contains(".badge", "Proposed");
  expect(!get("#approve").offsetWidth && !get('[data-impact="approved"]'), "Walkthrough must stay a preview");
  click("#guide-next");
  click("#guide-choices button");
  click("#guide-next");
  click("#guide-choices button:nth-child(2)");
  contains("#decision-title", "Option 2 approved");
  contains(".badge", "Approved");
  expect(get("#guide").hidden && get("#approve").hidden, "Keep existing receipt");
  expect(document.documentElement.scrollWidth <= innerWidth, "Approval overflow");
  document.body.textContent = "Approval passed";
} catch (error) {
  document.body.textContent = String(error);
}
</script>
"""


REOPEN = """
<script>
try {
  const get = selector => document.querySelector(selector);
  function expect(condition, message) {
    if (!condition) throw Error(message);
  }
  function contains(selector, value) {
    expect(get(selector).innerText.includes(value), selector + " should show " + value);
  }
  contains(".mode", "Read-only");
  expect(!get("#start-guide").offsetWidth && !get("#guide").offsetWidth, "Walkthrough in saved view");
  expect(!get(".scenario").offsetWidth && !get("#example").offsetWidth, "Simulation controls in archive");
  if (location.pathname === "/saved") {
    expect(document.querySelectorAll("a.record").length === 2, "Saved list");
    contains('a[href$="hall-repair-absent-11"]', "4 of 4 covered");
    contains('a[href$="team-day-absent-38"]', "1 uncovered");
  } else if (location.pathname.endsWith("absent-11")) {
    contains("#archive-title", "Hall repair");
    contains("#archive-note", "hall-repair-absent-11.json");
    contains(".effect", "Approved · Tech 22 at 13:00");
    get("#differences button:nth-child(2)").click();
    contains(".code", "P3");
    contains(".service", "13:45–14:15");
    get("#before").click();
    contains(".code", "P3");
    contains(".service", "13:40–14:10");
    expect(!get('[data-impact="approved"]'), "Changes in the original day");
    contains('.bar[data-visit="P1"]', "13:00–13:30");
    get("#after").click();
    contains(".effect", "Approved · Tech 22 at 13:45");
    contains(".follow", "14:25");
    expect(get('#paths > path[data-tech="22"][data-from="Hall"][data-to="Pool"]'), "Approved route");
  } else {
    contains("#record-status", "Partial approval");
    contains("#differences", "Needs rescheduling");
    contains(".badge", "Uncovered");
    contains(".code", "V301");
    get("#before").click();
    contains(".assigned", "Tech 38");
    contains(".badge", "Upcoming");
    get("#after").click();
    expect(get(".pin.uncovered") && get(".bar.uncovered"), "Outstanding visit lost");
  }
  expect(document.documentElement.scrollWidth <= innerWidth, "History overflow");
  document.body.textContent = "Reopen passed";
} catch (error) {
  document.body.textContent = String(error);
}
</script>
"""


@contextmanager
def running_board(root, checks):
    def render(session, **kwargs):
        return board.render(session, **kwargs).replace("</body>", checks + "</body>")

    with board.BoardServer(root, render) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server.origin
        finally:
            server.shutdown()
            worker.join()


def check_approval(browser, sizes):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "cases").mkdir()
        for name in ("team-day.json", "hall-repair.json"):
            shutil.copyfile(board.ROOT / "cases" / name, root / "cases" / name)
        with running_board(root, APPROVAL) as origin:
            for size in sizes:
                check_url(browser, origin + "/", "approval", size)
                hall = reopen(root / "local/board/hall-repair-absent-11.json")
                gap = reopen(root / "local/board/team-day-absent-38.json")
                if [c.visit for c in hall.review.changes] != ["P1", "P3"] or gap.review.uncovered != ("V301",):
                    raise SystemExit("Saved decisions disagree with the previews.")
        # Reopen in a fresh server and browser profile without the original Hall example.
        (root / "cases/hall-repair.json").unlink()
        with running_board(root, REOPEN) as origin:
            for size in sizes:
                for path in ("/saved", "/saved/hall-repair-absent-11", "/saved/team-day-absent-38"):
                    check_url(browser, origin + path, "reopen", size)


if __name__ == "__main__":
    sizes = ("1280,920", "390,844")
    check_approval(check_page("board", CHECK, sizes=sizes), sizes)
