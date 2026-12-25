"""Exercise the generated page in a temporary Chrome profile."""

from check_page import check_page

CHECK = """
<script>
try {
  const get = id => document.getElementById(id);
  const click = id => get(id).click();
  function expect(id, text) {
    if (!get(id).innerText.includes(text)) throw Error(id + " should contain " + text);
  }
  expect("outcome", "2 technicians fit");
  expect("details", "10 min overtime");
  click("tech-57");
  expect("details", "12:50");
  click("last");
  expect("current", "12:55");
  expect("details", "Only a 12:55 departure fits");
  click("plus");
  expect("outcome", "No replacement fits");
  expect("details", "1 min late");
  click("minus");
  expect("outcome", "1 technician fits");
  get("cases").querySelectorAll("input")[1].click();
  expect("current", "12:40");
  expect("tech-593", "Back 15:29");
  click("last");
  expect("tech-593", "Back 15:30");
  get("delay").value = 2;
  get("delay").dispatchEvent(new Event("input"));
  expect("outcome", "No replacement fits");
  expect("tech-593", "1 min overtime");
  if (!document.querySelector("#tech-593 .over")?.offsetWidth) throw Error("Missing overrun");
  click("resetButton");
  expect("current", "12:40");
  document.body.textContent = "Timeline passed";
} catch (error) {
  document.body.textContent = String(error);
}
</script>
"""


if __name__ == "__main__":
    check_page("timeline", CHECK)
