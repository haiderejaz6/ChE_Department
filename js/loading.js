/* ================================================================
   COURSE LOADING  —  which courses ran in which term, for which batch.
   Reads ./offerings.json (built by pipeline/build_offerings.py).
   Two views:
     semester  rows = semesters 1–8, columns = academic years
               (compare the same semester across years)
     cohort    rows = intake batches, columns = terms
               (follow one batch through the programme)
================================================================ */
let LOAD = null;
let loadView = "semester";

async function loadOfferings() {
  if (LOAD) return LOAD;
  try {
    const r = await fetch("./offerings.json");
    if (r.ok) LOAD = await r.json();
  } catch (e) {}
  return LOAD;
}

function ldChip(o, opts = {}) {
  const st = o.clos ? "clos" : (o.outline ? "outline" : "none");
  const cls = ["ld-chip", st, o.outline ? "has-outline" : "", opts.dropped ? "dropped" : ""].join(" ");
  let tags = "";
  if (o.change === "new")   tags += `<span class="ld-tag new">new</span>`;
  if (o.change === "moved") tags += `<span class="ld-tag moved">from S${o.prev_semester}</span>`;
  if (o.elective)           tags += `<span class="ld-tag elec">elec</span>`;
  if (o.flag)               tags += `<span class="ld-flag">⚑</span>`;
  const tip = [
    `<div class="th">${escH(o.code)} · ${escH(o.title)}</div>`,
    `<div class="tm">${o.lec}+${o.lab} credit hours · batch ${escH(o.batch)} (${escH(o.cohort)})</div>`,
    `<div class="tm">${o.clos ? `${o.clos} CLOs in Qalam${o.clo_code && o.clo_code !== o.code ? ` (as ${escH(o.clo_code)})` : ""}` : "CLOs pending — to be added in Qalam"}</div>`,
    `<div class="tm">${o.outline ? `Outline: courses/${escH(o.outline)}.md — click to open` : "No course outline in the repo"}</div>`,
    o.elective ? `<div class="tm">${escH(o.elective)}</div>` : "",
    o.prereq ? `<div class="tm">Pre-requisite as printed: ${escH(o.prereq)}</div>` : "",
    o.also_in_semester ? `<div class="tm">Also offered in semester ${o.also_in_semester}</div>` : "",
    opts.dropped ? `<div class="tm" style="color:#dc2626;">Not offered in this semester in 2026-27</div>` : "",
    o.flag ? `<div class="tm" style="color:#d97706;">⚑ ${escH(o.flag)}</div>` : "",
    o.note ? `<div class="tm">${escH(o.note)}</div>` : "",
  ].join("");
  const click = o.outline ? `onclick="openMdModal('${escA(o.outline)}','${escA(o.title)}')"` : "";
  return `<span class="${cls}" ${click} data-tip="${escA(tip)}"
    onmouseenter="showTip(event,this.dataset.tip)" onmouseleave="hideTip()">${escH(o.code)}${tags}</span>`;
}

function ldCell(list, head, droppedSet) {
  if (!list.length) return `<div class="ld-cell empty"><div class="ld-cellhd"><span>${head}</span><span>no data</span></div></div>`;
  const cr = list.filter(o => !o.elective).reduce((s, o) => s + o.lec + o.lab, 0);
  const chips = list.map(o => ldChip(o, { dropped: droppedSet && droppedSet.has(o.code) })).join("");
  return `<div class="ld-cell"><div class="ld-cellhd"><span>${head}</span><span class="ld-cr">${list.length} courses · ${cr} cr excl. electives</span></div>
    <div class="ld-chips">${chips}</div></div>`;
}

function renderLoading() {
  const host = document.getElementById("ld-body");
  if (!LOAD) { host.innerHTML = `<p class="ld-sub">offerings.json not found. Run <code>python pipeline/build_offerings.py</code>.</p>`; return; }
  document.querySelectorAll(".ld-toggle .fbtn").forEach(b => b.classList.toggle("active", b.dataset.v === loadView));
  const terms = LOAD.terms;
  const termById = Object.fromEntries(terms.map(t => [t.id, t]));
  const offs = LOAD.offerings;
  let html = "";

  if (loadView === "semester") {
    const years = [...new Set(terms.map(t => t.ay))];
    const cols = `110px repeat(${years.length}, minmax(0,1fr))`;
    html += `<div class="ld-table">`;
    html += `<div class="ld-row ld-colhd-row" style="grid-template-columns:${cols}"><div></div>${years.map(y => `<div class="ld-colhd">AY ${y}</div>`).join("")}</div>`;
    for (let s = 1; s <= 8; s++) {
      html += `<div class="ld-row" style="grid-template-columns:${cols}">
        <div class="ld-rowhd" style="border-left-color:${semColor(s)}"><b>Semester ${s}</b><span>${s % 2 ? "Fall" : "Spring"}</span></div>`;
      years.forEach(y => {
        const list = offs.filter(o => o.semester === s && termById[o.term].ay === y);
        const t = list[0] ? termById[list[0].term] : null;
        const head = t ? `${t.label} · ${list[0].cohort} (${list[0].batch})` : `AY ${y}`;
        const dropped = new Set(list.filter(o => o.dropped_next_year).map(o => o.code));
        html += ldCell(list, head, dropped);
      });
      html += `</div>`;
    }
    html += `</div>`;
  } else {
    const batches = [...new Set(offs.map(o => o.batch))].sort().reverse();
    const cols = `110px repeat(${terms.length}, minmax(0,1fr))`;
    html += `<div class="ld-table">`;
    html += `<div class="ld-row ld-colhd-row" style="grid-template-columns:${cols}"><div></div>${terms.map(t => `<div class="ld-colhd">${t.label}</div>`).join("")}</div>`;
    batches.forEach(b => {
      const mine = offs.filter(o => o.batch === b);
      html += `<div class="ld-row" style="grid-template-columns:${cols}">
        <div class="ld-rowhd"><b>${escH(mine[0].cohort)}</b><span>intake ${escH(b)}</span></div>`;
      terms.forEach(t => {
        const list = mine.filter(o => o.term === t.id);
        const head = list.length ? `${t.label} · Semester ${list[0].semester}` : t.label;
        html += ldCell(list, head, null);
      });
      html += `</div>`;
    });
    html += `</div>`;
  }

  // Notes: what changed, and what needs CLOs
  const ch = LOAD.changes || [];
  const label = c => c.change === "moved" ? `moved from semester ${c.prev_semester}`
    : c.change === "new" ? (c.also_in_semester ? `added (also in semester ${c.also_in_semester})` : "new") : "not offered in 2026-27";
  html += `<div class="ld-notes">
    <div class="ld-note"><h3>Changes from 2025-26 to 2026-27</h3><ul>
      ${ch.map(c => `<li>Semester ${c.semester} · <code>${escH(c.code)}</code> ${escH(c.title)} <span class="mu">— ${label(c)}</span></li>`).join("") || "<li class='mu'>None</li>"}
    </ul></div>
    <div class="ld-note"><h3>CLOs pending (to be added)</h3><ul>
      ${(LOAD.pending_clos || []).map(c => `<li><code>${escH(c.code)}</code> ${escH(c.title)}</li>`).join("") || "<li class='mu'>None</li>"}
    </ul></div>
  </div>
  <p class="ld-src">Fall 2025 and Spring 2026 are read from the Qalam CLO export, so a course that had no CLOs entered there is missing from those terms.
    Fall 2026 is from the department timetable and Spring 2027 from the course loading. Instructor names are not published here.</p>`;
  host.innerHTML = html;
}

window.setLoadView = function (v) { loadView = v; renderLoading(); };

async function buildLoading() {
  await loadOfferings();
  renderLoading();
}
