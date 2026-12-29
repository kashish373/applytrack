const $ = id => document.getElementById(id);
const STATUSES = ["saved", "applied", "interview", "offer", "rejected"];

async function api(method, path, body) {
  const response = await fetch("/api/" + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body && JSON.stringify(body),
  });
  if (response.status === 401 && path !== "login") showLogin(true);
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Please check the form");
  return data;
}

function showLogin(show) {
  $("login").hidden = !show;
  $("main").hidden = $("logout").hidden = show;
}

async function run(action) {
  $("message").textContent = "";
  try { await action(); } catch (error) { $("message").textContent = error.message; }
}

function statusSelect(job) {
  const select = document.createElement("select");
  select.setAttribute("aria-label", `Status for ${job.company}`);
  select.append(...STATUSES.map(s => new Option(s, s, false, s === job.status)));
  select.onchange = () => run(async () => {
    const { id, ...fields } = job;
    await api("PUT", `applications/${id}`, { ...fields, status: select.value });
    await refresh();
  });
  return select;
}

function row(job) {
  const tr = document.createElement("tr");
  let company = job.company;
  if (job.link) {
    company = document.createElement("a");
    company.href = job.link;
    company.textContent = job.company;
    company.target = "_blank";
    company.rel = "noopener noreferrer";
  }
  const remove = document.createElement("button");
  remove.textContent = "Delete";
  remove.onclick = () => run(async () => {
    if (!confirm(`Delete ${job.company}?`)) return;
    await api("DELETE", `applications/${job.id}`);
    await refresh();
  });
  for (const content of [company, job.role, job.deadline || "none", statusSelect(job), remove]) {
    tr.insertCell().append(content);
  }
  return tr;
}

async function refresh() {
  const params = new URLSearchParams({ q: $("q").value });
  if ($("filter").value) params.set("status", $("filter").value);
  const [jobs, stats] = await Promise.all([api("GET", "applications?" + params), api("GET", "stats")]);
  showLogin(false);
  $("rows").replaceChildren(...jobs.map(row));
  const parts = [...Object.entries(stats.by_status), ["due this week", stats.due_this_week]];
  $("stats").replaceChildren(...parts.map(([name, count]) => {
    const span = document.createElement("span");
    span.textContent = `${name}: ${count}`;
    return span;
  }));
}

$("login").onsubmit = event => {
  event.preventDefault();
  const action = event.submitter?.value || "login";
  run(async () => {
    await api("POST", action, Object.fromEntries(new FormData(event.target)));
    event.target.reset();
    await refresh();
  });
};
$("add").onsubmit = event => {
  event.preventDefault();
  run(async () => {
    const job = Object.fromEntries(new FormData(event.target));
    await api("POST", "applications", { ...job, deadline: job.deadline || null });
    event.target.reset();
    await refresh();
  });
};
$("logout").onclick = () => run(async () => { await api("POST", "logout"); showLogin(true); });
$("filter").append(...STATUSES.map(s => new Option(s, s)));
$("filter").onchange = () => run(refresh);
let timer;
$("q").oninput = () => { clearTimeout(timer); timer = setTimeout(() => run(refresh), 250); };

refresh().catch(() => showLogin(true));
