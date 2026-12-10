/* Resume Evaluator frontend: vanilla JS, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let CONCURRENCY = 1;  // replaced by the server's MAX_CONCURRENCY on load
let MAX_FILES = 20;   // replaced by the server's MAX_BATCH_FILES on load
const EMPTY_HTML = document.getElementById("empty").outerHTML;
const state = {
  job: null,          // parsed JobDescription
  jobSource: "",      // text the job was parsed from
  files: [],          // {id, file, status: queued|running|done|error, error?}
  results: [],        // {id, file, resume, match, elapsed_seconds}
  running: false,
  activeId: null,
};


/* ------------------------------------------------------------ utilities */
function toast(msg, type = "info", ms = 4200) {
  const t = document.createElement("div");
  t.className = `toast ${type}`;
  t.textContent = msg;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), ms);
}

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) {
    let detail = body?.detail ?? `${res.status} ${res.statusText}`;
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg).join("; ");
    throw new Error(detail);
  }
  return body;
}

const tierClass = (t) => ({ "Strong match": "t-strong", "Good match": "t-good", "Partial match": "t-partial" }[t] || "t-weak");
const scoreColor = (s) => (s >= 80 ? "var(--good)" : s >= 65 ? "var(--accent)" : s >= 50 ? "var(--warn)" : "var(--bad)");
const recLabel = (r) => ({ strong_hire: "Strong hire", hire: "Hire", maybe: "Maybe", no_hire: "No hire" }[r] || r);
const ext = (name) => (name.split(".").pop() || "").slice(0, 4);
const chips = (arr, cls = "") => (arr || []).map((s) => `<span class="chip ${cls}">${esc(s)}</span>`).join("") || `<span class="muted small">None</span>`;

/* ------------------------------------------------------------ health + theme */
async function checkHealth() {
  const el = $("#status");
  try {
    const h = await api("/api/health");
    CONCURRENCY = h.max_concurrency || 1;
    MAX_FILES = h.max_batch_files || 20;
    el.title = `${h.max_concurrency} at a time · ${h.request_delay_seconds}s pause between LLM calls`;
    el.className = `status ${h.api_key_configured ? "ok" : "err"}`;
    $("#status-text").textContent = h.api_key_configured ? h.model : "GROQ_API_KEY missing";
  } catch {
    el.className = "status err";
    $("#status-text").textContent = "Backend offline";
  }
}

function initTheme() {
  const saved = localStorage.getItem("theme");
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme-toggle").onclick = () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
  };
}

/* ------------------------------------------------------------ job */
function updateJdCount() {
  const n = $("#jd-text").value.length;
  $("#jd-count").textContent = `${n.toLocaleString()} characters`;
  updateEvaluateBtn();
}

async function parseJob() {
  const text = $("#jd-text").value.trim();
  if (text.length < 30) { toast("Paste a longer job description first.", "error"); return null; }
  const btn = $("#parse-job-btn");
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span> Analyzing`;
  try {
    state.job = await api("/api/job/parse", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    });
    state.jobSource = text;
    renderJob();
    toast("Job description analyzed.", "success");
    return state.job;
  } catch (e) {
    toast(`Job analysis failed: ${e.message}`, "error", 7000);
    return null;
  } finally {
    btn.disabled = false;
    btn.textContent = "Re-analyze";
  }
}

function renderJob() {
  const j = state.job;
  if (!j) { $("#job-view").classList.add("hidden"); return; }
  $("#job-view").classList.remove("hidden");
  $("#job-role").textContent = j.role;
  $("#job-seniority").textContent = j.seniority;
  $("#job-exp").textContent = j.minimum_experience_years ? `${j.minimum_experience_years}+ years` : "Not specified";
  $("#job-edu").textContent = j.education_required || "Not specified";
  const editable = (key, cls) => j[key].map((s, i) =>
    `<span class="chip ${cls}">${esc(s)}<button data-key="${key}" data-i="${i}" title="Remove">×</button></span>`).join("");
  $("#job-required").innerHTML = editable("required_skills", "accent") || `<span class="muted small">None found</span>`;
  $("#job-preferred").innerHTML = editable("preferred_skills", "") || `<span class="muted small">None found</span>`;
  $("#job-resp").innerHTML = j.responsibilities.map((r) => `<li>${esc(r)}</li>`).join("");
  $("#job-resp-count").textContent = j.responsibilities.length;
}

function initJobEditing() {
  $("#job-view").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-key]");
    if (!b) return;
    state.job[b.dataset.key].splice(+b.dataset.i, 1);
    renderJob();
  });
  $$(".chip-input").forEach((inp) => inp.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !inp.value.trim() || !state.job) return;
    e.preventDefault();
    const list = state.job[inp.dataset.target];
    const val = inp.value.trim();
    if (!list.some((s) => s.toLowerCase() === val.toLowerCase())) list.push(val);
    inp.value = "";
    renderJob();
  }));
  $("#job-json-btn").onclick = () => {
    $("#json-pre").textContent = JSON.stringify(state.job, null, 2);
    $("#json-modal").showModal();
  };
}

/* ------------------------------------------------------------ files */
let fileSeq = 0;
function addFiles(list) {
  const allowed = /\.(pdf|docx|txt)$/i;
  let skipped = 0, overLimit = 0;
  for (const f of list) {
    if (!allowed.test(f.name)) { skipped++; continue; }
    if (state.files.some((x) => x.file.name === f.name && x.file.size === f.size)) continue;
    if (state.files.length >= MAX_FILES) { overLimit++; continue; }
    state.files.push({ id: ++fileSeq, file: f, status: "queued" });
  }
  if (skipped) toast(`${skipped} file(s) skipped: only PDF, DOCX and TXT are supported.`, "error");
  if (overLimit) toast(`${overLimit} file(s) not added: the limit is ${MAX_FILES} resumes per run, to protect your Groq quota.`, "error", 7000);
  renderFiles();
}

function renderFiles() {
  const icons = { queued: "Queued", running: `<span class="spinner"></span>Evaluating`, done: "✓ Done", error: "✕ Failed" };
  $("#file-list").innerHTML = state.files.map((f) => `
    <li class="file-item" title="${esc(f.error || f.file.name)}">
      <span class="file-ext">${esc(ext(f.file.name))}</span>
      <span class="file-name">${esc(f.file.name)}</span>
      <span class="file-state ${f.status}">${icons[f.status]}</span>
      <button class="file-remove" data-id="${f.id}" ${state.running ? "disabled" : ""} aria-label="Remove">✕</button>
    </li>`).join("");
  updateEvaluateBtn();
}

function updateEvaluateBtn() {
  const pending = state.files.filter((f) => f.status !== "done").length;
  const btn = $("#evaluate-btn");
  btn.disabled = state.running || !pending || $("#jd-text").value.trim().length < 30;
  if (!state.running) btn.textContent = pending ? `Evaluate ${pending} candidate${pending > 1 ? "s" : ""}` : "Evaluate candidates";
}

/* Recursively read a dropped file or folder entry into a flat list of File objects. */
async function collectEntry(entry) {
  if (entry.isFile) return new Promise((res) => entry.file((f) => res([f]), () => res([])));
  const reader = entry.createReader();
  const all = [];
  // readEntries returns results in batches; keep reading until it returns an empty batch.
  for (;;) {
    const batch = await new Promise((res) => reader.readEntries(res, () => res([])));
    if (!batch.length) break;
    all.push(...batch);
  }
  return (await Promise.all(all.map(collectEntry))).flat();
}

function initDropzone() {
  const dz = $("#dropzone");
  $("#file-input").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  // Folder picker: keep only resume files, silently skipping everything else in the folder.
  $("#folder-input").addEventListener("change", (e) => {
    const files = [...e.target.files].filter((f) => /\.(pdf|docx|txt)$/i.test(f.name));
    if (!files.length) toast("No PDF, DOCX or TXT files found in that folder.", "error");
    else toast(`Found ${files.length} resume(s) in the folder.`, "success");
    addFiles(files);
    e.target.value = "";
  });
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
  dz.addEventListener("drop", async (e) => {
    const entries = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
    if (!entries.some((en) => en.isDirectory)) return addFiles(e.dataTransfer.files);
    const files = (await Promise.all(entries.map(collectEntry))).flat()
      .filter((f) => /\.(pdf|docx|txt)$/i.test(f.name));
    toast(`Found ${files.length} resume(s) in the dropped folder(s).`, files.length ? "success" : "error");
    addFiles(files);
  });
  $("#file-list").addEventListener("click", (e) => {
    const b = e.target.closest(".file-remove");
    if (!b || state.running) return;
    const id = +b.dataset.id;
    state.files = state.files.filter((f) => f.id !== id);
    state.results = state.results.filter((r) => r.id !== id);
    renderFiles(); renderResults();
  });
  $("#clear-files").onclick = () => {
    if (state.running) return;
    state.files = []; state.results = [];
    renderFiles(); renderResults();
  };
}

/* ------------------------------------------------------------ evaluation */
async function evaluateAll() {
  // (Re)analyze the job if it hasn't been parsed or the text changed since.
  const text = $("#jd-text").value.trim();
  if (!state.job || text !== state.jobSource) {
    const job = await parseJob();
    if (!job) return;
  }
  const queue = state.files.filter((f) => f.status !== "done");
  if (!queue.length) return;

  state.running = true;
  const btn = $("#evaluate-btn");
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span> Evaluating…`;
  $("#progress").classList.remove("hidden");
  let finished = 0;
  const total = queue.length;
  const setProgress = () => ($("#progress-bar").style.width = `${(finished / total) * 100}%`);
  setProgress();
  const jobJson = JSON.stringify(state.job);

  async function worker() {
    while (queue.length) {
      const item = queue.shift();
      item.status = "running"; item.error = null;
      renderFiles(); renderResults();
      try {
        const fd = new FormData();
        fd.append("job_json", jobJson);
        fd.append("file", item.file);
        const r = await api("/api/evaluate", { method: "POST", body: fd });
        state.results = state.results.filter((x) => x.id !== item.id);
        state.results.push({ id: item.id, ...r });
        item.status = "done";
      } catch (e) {
        item.status = "error"; item.error = e.message;
        toast(`${item.file.name}: ${e.message}`, "error", 7000);
      }
      finished++; setProgress();
      renderFiles(); renderResults();
    }
  }
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, total) }, worker));

  state.running = false;
  setTimeout(() => $("#progress").classList.add("hidden"), 600);
  renderFiles();
  const ok = state.files.filter((f) => f.status === "done").length;
  toast(`Evaluation complete: ${ok} of ${state.files.length} candidates scored.`, "success");
}

/* ------------------------------------------------------------ results */
function visibleResults() {
  const q = $("#search").value.trim().toLowerCase();
  const tier = $("#filter").value;
  const sort = $("#sort").value;
  let rows = state.results.filter((r) => {
    if (tier !== "all" && r.match.details.tier !== tier) return false;
    if (!q) return true;
    const hay = [r.match.details.name, r.file, ...(r.resume.skills || [])].join(" ").toLowerCase();
    return hay.includes(q);
  });
  const key = {
    score: (r) => r.match.score,
    skills: (r) => r.match.details.breakdown.dimensions.skills,
    experience: (r) => r.match.details.breakdown.dimensions.experience,
  }[sort];
  rows.sort(sort === "name" ? (a, b) => a.match.details.name.localeCompare(b.match.details.name) : (a, b) => key(b) - key(a));
  return rows;
}

function renderStats() {
  const rs = state.results;
  $("#st-count").textContent = rs.length;
  $("#st-avg").textContent = rs.length ? (rs.reduce((s, r) => s + r.match.score, 0) / rs.length).toFixed(1) : "–";
  $("#st-strong").textContent = rs.filter((r) => r.match.details.tier === "Strong match").length;
  const top = [...rs].sort((a, b) => b.match.score - a.match.score)[0];
  $("#st-top").textContent = top ? `${top.match.details.name} · ${top.match.score}` : "–";
  $("#export-csv").disabled = $("#export-json").disabled = !rs.length;
}

function cardHTML(r, rank) {
  const d = r.match.details;
  const dims = d.breakdown.dimensions;
  const s = r.match.score;
  const dim = (label, v) => `
    <div class="dim"><div class="dim-top"><span>${label}</span><b>${v}</b></div>
    <div class="meter"><i style="width:${v}%;background:${scoreColor(v)}"></i></div></div>`;
  const matched = (d.matching || []).map((m) => m.skill);
  return `
  <article class="card" data-id="${r.id}">
    <div style="display:flex;flex-direction:column;align-items:center;gap:6px">
      <div class="ring" style="--p:${s};--c:${scoreColor(s)}"><span>${Math.round(s)}<small>%</small></span></div>
      <span class="rank">#${rank}</span>
    </div>
    <div class="card-main">
      <div class="card-head">
        <h3>${esc(d.name)}</h3>
        <span class="badge ${tierClass(d.tier)}">${esc(d.tier)}</span>
        <span class="rec">${esc(recLabel(d.recommendation))}</span>
      </div>
      <div class="contact">${esc([r.resume.headline, `${r.resume.total_experience_in_years} yrs experience`, r.file].filter(Boolean).join(" · "))}</div>
      <p class="verdict">${esc(d.short_final_verdict)}</p>
      <div class="dims">${dim("Skills", dims.skills)}${dim("Experience", dims.experience)}${dim("Responsibilities", dims.responsibilities)}${dim("Education", dims.education)}</div>
      <div class="chips">${matched.slice(0, 8).map((m) => `<span class="chip good">✓ ${esc(m)}</span>`).join("")}${d.missing_required.slice(0, 6).map((m) => `<span class="chip bad">✕ ${esc(m)}</span>`).join("")}</div>
      ${d.flags.length ? `<div class="flags">${d.flags.map((f) => `<span class="chip warn">⚠ ${esc(f)}</span>`).join("")}</div>` : ""}
    </div>
    <div class="card-side">
      <button class="btn ghost" data-open="${r.id}">Details →</button>
    </div>
  </article>`;
}

function skeletonHTML(f) {
  return `<article class="card skeleton">
    <div class="ring" style="--p:0"><span class="spinner" style="color:var(--accent)"></span></div>
    <div class="card-main"><strong>${esc(f.file.name)}</strong>
      <div class="skeleton-line" style="width:70%"></div><div class="skeleton-line" style="width:90%"></div><div class="skeleton-line" style="width:45%"></div>
      <span class="muted small">Parsing resume and scoring against the job…</span></div>
  </article>`;
}

function renderResults() {
  renderStats();
  const rows = visibleResults();
  const running = state.files.filter((f) => f.status === "running");
  const ranked = [...state.results].sort((a, b) => b.match.score - a.match.score).map((r) => r.id);
  const empty = !rows.length && !running.length;
  $("#results").innerHTML = empty
    ? (state.results.length
        ? `<div class="empty"><h3>No matches</h3><p class="muted">No candidates match the current search or filter.</p></div>`
        : EMPTY_HTML)
    : rows.map((r) => cardHTML(r, ranked.indexOf(r.id) + 1)).join("") + running.map(skeletonHTML).join("");
}

/* ------------------------------------------------------------ drawer */
function openDrawer(id) {
  state.activeId = id;
  const r = state.results.find((x) => x.id === id);
  if (!r) return;
  const d = r.match.details;
  $("#drawer-title").innerHTML = `
    <h2>${esc(d.name)}</h2>
    <div class="card-head" style="margin-top:6px">
      <span class="badge ${tierClass(d.tier)}">${esc(d.tier)} · ${r.match.score}%</span>
      <span class="rec">${esc(recLabel(d.recommendation))}</span>
      <span class="muted small">${esc(r.file)} · ${r.elapsed_seconds}s</span>
    </div>`;
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === "analysis"));
  renderDrawerTab("analysis");
  $("#drawer").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
  $("#scrim").classList.remove("hidden");
}

function closeDrawer() {
  $("#drawer").classList.remove("open");
  $("#drawer").setAttribute("aria-hidden", "true");
  $("#scrim").classList.add("hidden");
}

function renderDrawerTab(tab) {
  const r = state.results.find((x) => x.id === state.activeId);
  if (!r) return;
  const d = r.match.details, b = d.breakdown, res = r.resume;
  const list = (arr) => arr?.length ? `<ul>${arr.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<span class="muted small">None</span>`;
  let html = "";
  if (tab === "analysis") {
    html = `
      <div class="block"><h4>Verdict</h4><p style="margin:0">${esc(d.short_final_verdict)}</p></div>
      <div class="block"><h4>How the score was built</h4>
        <div class="score-split">
          <div><span class="muted small">LLM rubric (${b.weights.llm * 100}%)</span><strong>${b.llm_weighted}</strong></div>
          <div><span class="muted small">Rule checks (${b.weights.rules * 100}%)</span><strong>${b.rules_weighted}</strong></div>
          <div><span class="muted small">LLM overall %</span><strong>${d.llm_overall_percentage}</strong></div>
        </div>
        <p class="muted small" style="margin:10px 0 0">Keyword coverage: required ${b.keyword_coverage.required_coverage}%${b.keyword_coverage.preferred_coverage != null ? `, preferred ${b.keyword_coverage.preferred_coverage}%` : ""} · Experience: ${b.experience_fit.candidate_years} of ${b.experience_fit.required_years} yrs required</p>
        ${d.flags.length ? `<div class="chips" style="margin-top:10px">${chips(d.flags, "warn")}</div>` : ""}
      </div>
      <div class="grid-2">
        <div class="block"><h4 style="color:var(--good)">Strengths</h4>${list(d.strengths)}</div>
        <div class="block"><h4 style="color:var(--bad)">Concerns</h4>${list(d.concerns)}</div>
      </div>
      <div class="block"><h4>Matching skills, with quotes found in the CV ${d.evidence_verified_rate != null ? `<span class="chip ${d.evidence_verified_rate === 100 ? "good" : "warn"}">${d.evidence_verified_rate}% verified</span>` : ""}</h4>
        <div class="evidence">${(d.matching || []).map((m) => `<div><span class="chip good">✓ ${esc(m.skill)}</span><span>“${esc(m.quote)}”${m.location ? ` · <i>${esc(m.location)}</i>` : ""}</span></div>`).join("") || `<span class="muted small">None</span>`}</div>
      </div>
      ${(d.unverified_matches || []).length ? `
      <div class="block"><h4 style="color:var(--warn)">Removed claims (quote not found in the CV)</h4>
        <div class="evidence">${d.unverified_matches.map((m) => `<div><span class="chip warn">${esc(m.skill)}</span><span>“${esc(m.quote)}”</span></div>`).join("")}</div>
      </div>` : ""}
      <div class="grid-2">
        <div class="block"><h4>Missing required</h4><div class="chips">${chips(d.missing_required, "bad")}</div></div>
        <div class="block"><h4>Missing preferred</h4><div class="chips">${chips(d.missing_preferred, "warn")}</div></div>
      </div>
      <div class="grid-2">
        <div class="block"><h4>Experience</h4><p style="margin:0" class="muted">${esc(d.experience_assessment)}</p></div>
        <div class="block"><h4>Education</h4><p style="margin:0" class="muted">${esc(d.education_assessment)}</p></div>
      </div>
      <div class="block"><h4>Suggested interview questions</h4>${list(d.interview_questions)}</div>`;
  } else if (tab === "resume") {
    html = `
      <div class="block"><h4>Contact</h4>
        <p style="margin:0">${esc([res.email, res.phone, res.location].filter(Boolean).join(" · ") || "Not provided")}</p>
        ${res.headline ? `<p class="muted" style="margin:6px 0 0">${esc(res.headline)}</p>` : ""}
      </div>
      <div class="block"><h4>Skills (${res.skills.length})</h4><div class="chips">${chips(res.skills)}</div></div>
      <div class="block"><h4>Experience · ${res.total_experience_in_years} yrs</h4>
        <div class="timeline">${res.experiences.map((e) => `
          <div class="tl-item"><h5>${esc(e.role)}${e.company ? ` · ${esc(e.company)}` : ""}</h5>
            <span class="muted small">${esc(e.duration)}${e.duration_months ? ` (${e.duration_months} mo)` : ""}</span>
            <p>${esc(e.description)}</p><div class="chips">${(e.skills_used || []).map((s) => `<span class="chip">${esc(s)}</span>`).join("")}</div>
          </div>`).join("") || `<span class="muted small">None</span>`}</div>
      </div>
      <div class="block"><h4>Education</h4>${list(res.education.map((e) => [e.degree, e.field, e.institution, e.year].filter(Boolean).join(" · ")))}</div>
      <div class="grid-2">
        <div class="block"><h4>Projects</h4>${list(res.projects)}</div>
        <div class="block"><h4>Certifications</h4>${list(res.certifications)}</div>
      </div>`;
  } else {
    html = `<pre>${esc(JSON.stringify({ resume: r.resume, match: r.match }, null, 2))}</pre>`;
  }
  $("#drawer-body").innerHTML = html;
  $("#drawer-body").scrollTop = 0;
}

/* ------------------------------------------------------------ export */
function download(name, content, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([content], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function exportCSV() {
  const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const head = ["Rank", "Name", "Email", "Phone", "File", "Final score", "Tier", "Recommendation", "Skills", "Experience", "Responsibilities", "Education", "Years", "Matching skills", "Missing required", "Verdict"];
  const rows = [...state.results].sort((a, b) => b.match.score - a.match.score).map((r, i) => {
    const d = r.match.details, dm = d.breakdown.dimensions;
    return [i + 1, d.name, r.resume.email, r.resume.phone, r.file, r.match.score, d.tier, recLabel(d.recommendation),
      dm.skills, dm.experience, dm.responsibilities, dm.education, r.resume.total_experience_in_years,
      d.matching.map((m) => m.skill).join("; "), d.missing_required.join("; "), d.short_final_verdict].map(cell).join(",");
  });
  download("candidate-ranking.csv", [head.map(cell).join(","), ...rows].join("\n"), "text/csv");
}

function exportJSON() {
  const data = { job: state.job, generated_at: new Date().toISOString(),
    results: [...state.results].sort((a, b) => b.match.score - a.match.score) };
  download("candidate-ranking.json", JSON.stringify(data, null, 2), "application/json");
}

/* ------------------------------------------------------------ samples */
// Sample job descriptions come from the samples/ folder, so they match the sample resumes.
// "Junior AI Engineer (Fresher / 0-1 years)" -> title "Junior AI Engineer", detail "Fresher / 0-1 years"
function splitTitle(t) {
  const m = t.match(/^(.*?)\s*\((.*?)\)\s*(?:,\s*(.*))?$/);
  if (!m) return { title: t, detail: "" };
  return { title: m[1], detail: [m[2], m[3]].filter(Boolean).join(" · ") };
}

async function initSamples() {
  const wrap = $("#sample-menu"), trigger = $("#sample-trigger"), list = $("#sample-list");
  let samples = [];
  try { samples = await api("/api/samples"); } catch { /* hidden below */ }
  if (!samples.length) { wrap.classList.add("hidden"); return; }

  list.innerHTML = `<div class="menu-label">Sample jobs</div>` + samples.map((s, i) => {
    const { title, detail } = splitTitle(s.title);
    return `<button class="menu-item" role="menuitem" data-i="${i}">${esc(title)}${detail ? `<small>${esc(detail)}</small>` : ""}</button>`;
  }).join("");

  const setOpen = (open) => {
    list.classList.toggle("hidden", !open);
    trigger.setAttribute("aria-expanded", String(open));
    if (open) list.querySelector(".menu-item")?.focus();
  };
  trigger.onclick = (e) => { e.stopPropagation(); setOpen(list.classList.contains("hidden")); };
  list.onclick = (e) => {
    const item = e.target.closest(".menu-item");
    if (!item) return;
    const sample = samples[+item.dataset.i];
    $("#jd-text").value = sample.text;
    updateJdCount();
    setOpen(false);
    trigger.focus();
    toast(`Loaded sample: ${splitTitle(sample.title).title}`, "success", 2500);
  };
  list.onkeydown = (e) => {   // arrow keys move through the menu, Escape closes it
    const items = $$(".menu-item", list), i = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
    if (e.key === "Escape") { setOpen(false); trigger.focus(); }
  };
  document.addEventListener("click", (e) => { if (!wrap.contains(e.target)) setOpen(false); });
}

/* ------------------------------------------------------------ boot */
function init() {
  initTheme();
  checkHealth();
  initJobEditing();
  initDropzone();
  $("#jd-text").addEventListener("input", updateJdCount);
  initSamples();
  $("#parse-job-btn").onclick = parseJob;
  $("#evaluate-btn").onclick = evaluateAll;
  ["input", "change"].forEach((ev) => ["#search", "#filter", "#sort"].forEach((s) => $(s).addEventListener(ev, renderResults)));
  $("#results").addEventListener("click", (e) => {
    const b = e.target.closest("[data-open]");
    if (b) openDrawer(+b.dataset.open);
  });
  $$(".tab").forEach((t) => (t.onclick = () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === t));
    renderDrawerTab(t.dataset.tab);
  }));
  $("#drawer-close").onclick = closeDrawer;
  $("#scrim").onclick = closeDrawer;
  document.addEventListener("keydown", (e) => e.key === "Escape" && closeDrawer());
  $("#export-csv").onclick = exportCSV;
  $("#export-json").onclick = exportJSON;
  updateJdCount();
}
init();
