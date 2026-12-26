// Use the same forecasts and checked options as the regular board. Keep the
// practice selections separate from the active disruption and its receipts.
function walkthroughCases(team, hall) {
  if (!team || !hall) return [];
  const absent = hall.absences.find(r => r.tech === 11);
  const away = team.absences.find(r => r.tech === 38);
  const partial = away?.options[0];
  const gap = partial?.gaps.find(g => g.visit === "V301");
  const stop = (rows, id) => rows.flatMap(r => r.stops).find(s => s.id === id);
  const late = team.overruns.findIndex(r => r.stops[1]?.id === "V102" && r.stops[1].missed_lock);
  // A local example can be missing or edited. Only offer the guide where
  // both finish times, both Hall plans and the two Market visits exist.
  if (late < 1 || absent?.options.length !== 2 || !gap || partial.gaps.length !== 1) return [];

  const delays = team.overruns.slice(late - 1, late + 1);
  const [mill, clinic] = delays[0].stops;
  const drive = clinic.arrive - mill.finish;
  const market = [stop(partial.routes, gap.visit), stop(partial.routes, "V103")];
  if (mill.site !== "Mill" || clinic.site !== "Clinic"
      || !absent.options.every(p => !p.gaps.length && p.changes.some(c => c.visit === "P1")
        && stop(p.routes, "P1")?.site === "Hall" && stop(p.routes, "P3")?.site === "Pool")
      || !market.every(s => s?.site === "Market" && s.skill === "motor")) return [];
  return [
    {
      day: "team-day", focus: mill.id, context: "Locked appointment",
      title: `Can the Clinic visit start at ${clock(clinic.planned[0])}?`,
      prompt: `Tech ${delays[0].tech} is still at the Mill. Try both finish times.`,
      hint: `The drive takes ${drive} minutes. The Clinic has a locked start.`,
      choices: delays.map(route => {
        const [repair, visit] = route.stops;
        return {
          route, focus: visit.id, label: "Finish " + clock(repair.finish),
          summary: "Clinic · " + clock(visit.arrive) + " arrival",
          heading: `${visit.missed_lock ? "Blocked" : "On time"} · Arrival at ${clock(visit.arrive)}`,
          text: visit.missed_lock
            ? `After the ${drive}-minute drive, Tech ${route.tech} misses the locked start by one minute.`
            : `The ${drive}-minute drive gets Tech ${route.tech} there with no time to spare.`,
          warning: visit.missed_lock
        };
      })
    },
    {
      day: "hall-repair", route: absent, focus: "P1", context: "Two complete plans",
      title: "Who should cover the Hall?",
      prompt: "Tech 11 is absent. Compare how two replacements affect the Pool visit.",
      hint: "Both plans cover every visit. Check how much driving and how many changes each requires.",
      choices: absent.options.map(plan => {
        const repair = plan.changes.find(c => c.visit === "P1").proposed;
        const pool = stop(plan.routes, "P3");
        const count = plan.changes.length;
        return {
          plan, focus: "P1", label: assignment(repair), summary: "Hall · Tech " + repair.technician,
          heading: `${count} ${count === 1 ? "change" : "changes"} · ${plan.drive} min driving`,
          text: `The Hall starts at ${clock(repair.start)}. ` + (pool.start === pool.planned[0]
            ? `The Pool keeps its ${clock(pool.start)} start.`
            : `The Pool moves from ${clock(pool.planned[0])} to ${clock(pool.start)}.`)
        };
      })
    },
    {
      day: "team-day", route: away, focus: gap.visit, context: "One visit needs cover",
      title: "Which Market visit needs a new time?",
      prompt: "Tech 38 is absent. Check the two motor repairs at the same site.",
      hint: `The open job takes ${gap.minutes} minutes. Check each appointment by ID.`,
      choices: market.map(visit => {
        const open = visit.start === null;
        const owner = partial.routes.find(r => r.stops.includes(visit));
        return {
          plan: partial, focus: visit.id, label: visit.id + " at " + clock(visit.planned[0]),
          summary: "Market · " + gap.visit + " open",
          heading: open ? visit.id + " needs rescheduling" : visit.id + " stays covered",
          text: open ? gap.reasons.join(". ") + "."
            : `Tech ${owner.tech} covers this visit. Keep ${gap.visit} open for rescheduling.`,
          warning: open
        };
      })
    }
  ];
}

function setupWalkthrough(cases) {
  const start = $("start-guide"), panel = $("guide"), title = $("guide-title");
  const choices = $("guide-choices"), result = $("guide-result"), next = $("guide-next");
  const scenario = document.querySelector(".scenario");
  const example = $("example");
  let previous, index, picks;
  start.hidden = false;

  function display(item, choice) {
    example.value = item.day;
    setDay(examples[item.day]);
    preview = choice?.plan;
    const rows = preview?.routes ?? forecastRows(choice?.route ?? item.route);
    const focus = choice?.focus ?? item.focus;
    $("map-label").textContent = "Route map";
    $("detail-title").textContent = "Visit details";
    $("schedule-label").textContent = preview ? "Plan preview" : "Team forecast";
    drawDay(rows, focus);
    for (const [i, button] of [...choices.children].entries()) {
      button.setAttribute("aria-pressed", item.choices[i] === choice);
    }
    result.className = !choice ? "" : choice.warning ? "warning" : "outcome";
    result.replaceChildren();
    add(result, "strong", "", choice?.heading ?? item.context);
    add(result, "span", "", choice?.text ?? item.hint);
    next.disabled = !choice;
  }

  function go(number) {
    index = number;
    const item = cases[index];
    choices.replaceChildren();
    $("guide-back").hidden = !index;
    $("guide-progress").textContent = item ? `Walkthrough · ${index + 1} of ${cases.length}` : "Walkthrough complete";
    title.textContent = item?.title ?? "Review a case in the simulator";
    $("guide-prompt").textContent = item?.prompt ?? "Pick a case to explore your last choice. No decisions were saved.";
    result.hidden = !item;
    $("recorded").hidden = !!item;
    next.disabled = false;
    next.textContent = !item ? "Done" : index + 1 === cases.length ? "Summary" : "Next case";
    if (item) {
      for (const choice of item.choices) {
        add(choices, "button", "", choice.label).onclick = () => {
          picks[index] = choice;
          display(item, choice);
        };
      }
      display(item, picks[index]);
    } else {
      for (const [i, choice] of picks.entries()) {
        add(choices, "button", "", choice.summary).onclick = () => leave(cases[i], choice);
      }
    }
    focusQuestion();
  }

  function leave(item, choice) {
    panel.hidden = $("to-guide").hidden = true;
    scenario.hidden = example.disabled = false;
    example.value = item?.day ?? previous.day;
    loadExample();
    if (!item) {
      select(previous.visit);
      start.focus();
      return;
    }
    if (choice.route) showOverrun(overruns.indexOf(choice.route) + 1);
    else {
      $("absent").value = item.route.tech;
      show(item.route);
    }
    showPlan(choice.plan, choice.plan?.gaps[0]?.visit ?? choice.focus);
    const control = choice.plan ? $("options").children[disruption.options.indexOf(choice.plan)] : $("minutes");
    control.focus({preventScroll: true});
    scenario.scrollIntoView({block: "start"});
    control.scrollIntoView({block: "nearest"});
  }

  start.onclick = () => {
    previous = {day: example.value, visit: current};
    picks = [];
    scenario.hidden = example.disabled = true;
    panel.hidden = $("to-guide").hidden = false;
    go(0);
  };
  $("guide-back").onclick = () => go(index - 1);
  next.onclick = () => index === cases.length ? leave() : go(index + 1);
  $("exit-guide").onclick = () => leave();
  document.addEventListener("keydown", event => {
    if (!panel.hidden && event.key === "Escape") leave();
  });
  function focusQuestion() {
    title.focus({preventScroll: true});
    panel.scrollIntoView({block: "start"});
  }
  $("to-guide").onclick = focusQuestion;
}

const walkthrough = walkthroughCases(examples["team-day"], examples["hall-repair"]);
if (walkthrough.length) setupWalkthrough(walkthrough);
