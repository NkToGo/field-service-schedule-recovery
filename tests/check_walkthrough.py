"""Verify the standalone public demo with the same Chrome runner as the board."""

from check_page import check_page

CHECK = """
<script>
(async () => {
  const get = id => document.getElementById(id);
  const click = id => get(id).click();
  function expect(id, text) {
    if (!get(id).innerText.includes(text)) throw Error(id + " should include " + text);
    if (document.documentElement.scrollWidth > innerWidth) throw Error("Horizontal overflow");
  }
  async function navigate(link, name) {
    const changed = new Promise(resolve => window.addEventListener("hashchange", resolve, {once:true}));
    link.click();
    await changed;
    if (document.querySelector("nav [aria-current]").hash !== "#" + name ||
        document.activeElement !== get("question")) throw Error("Navigation to " + name);
  }

  expect("question", "Hall");
  expect("schedule", "No cover");
  click("first");
  expect("outcome", "stays at 13:40");
  expect("schedule", "13:10 · Tech 33");
  expect("schedule", "70 min");
  click("second");
  expect("outcome", "moves to 13:45");
  expect("schedule", "13:00 · Tech 22");
  expect("schedule", "65 min");
  expect("schedule", "4 of 4 · 2 changes");
  click("reset");
  expect("schedule", "No cover");

  await navigate(get("next"), "clinic");
  expect("time", "12:56");
  click("first");
  expect("outcome", "On time");
  expect("schedule", "13:15");
  click("second");
  expect("outcome", "Missed by 1 minute");
  expect("schedule", "13:16");
  const slider = get("finish");
  if (!slider.offsetWidth || slider.max !== "14") throw Error("Missing finish times");
  for (let i = 0; i <= 14; i++) {
    slider.value = i;
    slider.dispatchEvent(new Event("input"));
    expect("time", i < 4 ? "12:" + (56+i) : "13:" + String(i-4).padStart(2, "0"));
    expect("schedule", "13:" + (11+i));
    expect("outcome", i <= 4 ? "On time" : "Missed by " + (i-4));
  }
  click("first");
  expect("time", "13:00");

  await navigate(get("next"), "market");
  expect("outcome", "One repair still fits");
  click("first");
  expect("outcome", "13:20 needs rescheduling");
  expect("schedule", "Unassigned");
  click("second");
  expect("outcome", "14:00 stays covered");
  expect("schedule", "Tech 14");
  if (slider.offsetWidth) throw Error("Slider outside Clinic");
  await navigate(document.querySelector('nav a[href="#hall"]'), "hall");
  expect("schedule", "No cover");
  document.body.textContent = "Walkthrough passed";
})().catch(error => { document.body.textContent = error.message; });
</script>
"""

if __name__ == "__main__":
    check_page("walkthrough", CHECK, sizes=("1280,920", "390,844", "320,720"))
