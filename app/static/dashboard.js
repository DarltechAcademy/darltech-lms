const $ = (id) => document.getElementById(id);
const CIRC = 2 * Math.PI * 49;

let currentUser = null;
let allCourses = [];
let doneSet = new Set();
let activeCourseId = null;
let activeLessons = [];
let activeLessonId = null;
let savedSpeed = 1.0;

function toast(msg) {
  const el = $("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window._t);
  window._t = setTimeout(() => el.classList.add("hidden"), 4500);
}

function el(tag, props, text) {
  const node = document.createElement(tag);
  if (props) Object.assign(node, props);
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(url, opts) {
  const r = await fetch(url, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "Request failed");
  return d;
}

async function logout() {
  await fetch("/auth/logout", { method: "POST" });
  window.location.href = "/";
}

async function loadSummary() {
  const s = await api("/portal/summary");
  doneSet = new Set(s.done_keys || []);
  const pct = s.total_lessons > 0 ? Math.min(100, Math.round((s.done_lessons / s.total_lessons) * 100)) : 0;

  if ($("stat-lessons")) $("stat-lessons").textContent = s.total_lessons;
  if ($("prog-lessons")) $("prog-lessons").textContent = s.done_lessons + " / " + s.total_lessons;
  if ($("ring-pct")) $("ring-pct").textContent = pct + "%";
  if ($("ring-stroke")) $("ring-stroke").style.strokeDashoffset = String(CIRC - (CIRC * pct) / 100);
  if ($("featured-bar")) $("featured-bar").style.width = pct + "%";
  if ($("featured-sub")) $("featured-sub").textContent = "In Progress \u2022 " + pct + "% Complete";

  const statVals = document.querySelectorAll(".mini-stats .stat-val");
  if (statVals[1]) statVals[1].textContent = s.done_assignments;
  if (statVals[2]) statVals[2].textContent = s.projects_count;
  if (statVals[3]) statVals[3].textContent = s.certs_count;

  const badge = document.querySelector(".badge-count");
  if (badge) badge.textContent = s.unread_messages;
}

function switchTab(tab, btn) {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");

  $("tab-overview").classList.toggle("hidden", tab !== "overview");
  $("tab-courses").classList.toggle("hidden", tab !== "courses");

  const isExtra = tab !== "overview" && tab !== "courses";
  $("tab-extra").classList.toggle("hidden", !isExtra);
  if (isExtra) loadExtraTab(tab);
}

function openTabByName(tab) {
  const btn = document.querySelector('.nav-btn[data-tab="' + tab + '"]');
  switchTab(tab, btn);
}

async function loadExtraTab(tab) {
  const box = $("tab-extra");
  box.innerHTML = "";
  const titleMap = {
    community: "Community",
    assignments: "Assignments",
    quizzes: "Quizzes",
    projects: "Projects",
    certificates: "Certificates",
    messages: "Messages",
    profile: "Profile",
    settings: "Settings",
  };
  box.appendChild(el("h2", { style: "margin-top:0;color:#0c2146;" }, titleMap[tab] || tab));

  try {
    if (tab === "community") await renderCommunity(box);
    else if (tab === "assignments") await renderAssignments(box);
    else if (tab === "quizzes") await renderQuizzes(box);
    else if (tab === "projects") await renderProjects(box);
    else if (tab === "certificates") await renderCertificates(box);
    else if (tab === "messages") await renderMessages(box);
    else if (tab === "profile") renderProfile(box);
    else if (tab === "settings") await renderSettings(box);
  } catch (err) {
    box.appendChild(el("p", { className: "muted" }, err.message));
  }
}

async function renderCommunity(box) {
  const tInput = el("input", { placeholder: "Post title", style: "width:100%;padding:9px;margin-bottom:8px;border:1px solid #d1d5db;border-radius:8px;" });
  const bInput = el("input", { placeholder: "Ask a question or share progress...", style: "width:100%;padding:9px;margin-bottom:8px;border:1px solid #d1d5db;border-radius:8px;" });
  const btn = el("button", { type: "button", className: "btn btn-red", style: "margin-bottom:16px;" }, "Publish Post");
  btn.onclick = async () => {
    if (!tInput.value.trim() || !bInput.value.trim()) return toast("Enter both title and message.");
    await api("/portal/community", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: tInput.value, body: bInput.value }),
    });
    toast("Posted!");
    loadExtraTab("community");
  };
  box.append(tInput, bInput, btn);

  const posts = await api("/portal/community");
  if (!posts.length) return box.appendChild(el("p", { className: "muted" }, "No posts yet. Start the first discussion."));
  posts.forEach((p) => {
    const row = el("div", { className: "feed-row" });
    const left = el("div");
    left.append(
      el("div", { className: "feed-heading" }, p.title),
      el("div", { className: "feed-sub" }, p.author_name + " \u2022 " + p.body),
    );
    row.append(left, el("span", { className: "feed-time" }, p.created_at));
    box.appendChild(row);
  });
}

async function renderAssignments(box) {
  const items = await api("/portal/assignments");
  if (!items.length) return box.appendChild(el("p", { className: "muted" }, "No assignments posted yet."));
  items.forEach((a) => {
    const row = el("div", { style: "padding:12px 0;border-bottom:1px solid #eef2f7;" });
    row.append(
      el("div", { className: "feed-heading" }, a.title + " (Due: " + a.due_date + ")"),
      el("p", { className: "muted", style: "margin:4px 0 8px;" }, a.instructions),
    );
    const inp = el("input", {
      value: a.submitted_url || "",
      placeholder: "Paste GitHub or live project URL",
      style: "width:70%;padding:8px;border:1px solid #d1d5db;border-radius:8px;margin-right:8px;",
    });
    const sub = el("button", { type: "button", className: "btn btn-navy" }, a.submitted_url ? "Update" : "Submit");
    sub.onclick = async () => {
      if (!inp.value.trim()) return toast("Paste a submission link.");
      await api("/portal/assignments/" + a.id + "/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ submission_url: inp.value }),
      });
      toast("Assignment submitted!");
      loadSummary();
      loadExtraTab("assignments");
    };
    row.append(inp, sub);
    box.appendChild(row);
  });
}

async function renderQuizzes(box) {
  const quizzes = await api("/portal/quizzes");
  if (!quizzes.length) return box.appendChild(el("p", { className: "muted" }, "No quizzes published yet."));
  quizzes.forEach((q, idx) => {
    const wrap = el("div", { style: "padding:12px 0;border-bottom:1px solid #eef2f7;" });
    wrap.appendChild(el("div", { className: "feed-heading" }, (idx + 1) + ". " + q.question));
    q.options.forEach((opt, i) => {
      const b = el("button", { type: "button", className: "lesson", style: "margin-top:6px;" }, opt);
      b.onclick = async () => {
        const res = await api("/portal/quizzes/" + q.id + "/answer", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ selected_index: i }),
        });
        toast(res.is_correct ? "Correct answer!" : "Not quite — try again.");
        loadExtraTab("quizzes");
      };
      wrap.appendChild(b);
    });
    if (q.answered) {
      wrap.appendChild(el("p", { className: "muted" }, q.is_correct ? "Status: Correct" : "Status: Try again"));
    }
    box.appendChild(wrap);
  });
}

async function renderProjects(box) {
  const cId = el("input", { type: "number", placeholder: "Course ID (e.g. 1)", style: "width:100%;padding:9px;margin-bottom:8px;border:1px solid #d1d5db;border-radius:8px;" });
  const t = el("input", { placeholder: "Project title", style: "width:100%;padding:9px;margin-bottom:8px;border:1px solid #d1d5db;border-radius:8px;" });
  const u = el("input", { placeholder: "GitHub / Demo URL", style: "width:100%;padding:9px;margin-bottom:8px;border:1px solid #d1d5db;border-radius:8px;" });
  const btn = el("button", { type: "button", className: "btn btn-red", style: "margin-bottom:16px;" }, "Submit Project");
  btn.onclick = async () => {
    if (!cId.value || !t.value.trim() || !u.value.trim()) return toast("Fill all project fields.");
    await api("/portal/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ course_id: Number(cId.value), title: t.value, repo_url: u.value }),
    });
    toast("Project submitted!");
    loadSummary();
    loadExtraTab("projects");
  };
  box.append(cId, t, u, btn);

  const list = await api("/portal/projects");
  list.forEach((p) => {
    const row = el("div", { className: "feed-row" });
    row.append(el("div", { className: "feed-heading" }, p.title + " — " + p.repo_url), el("span", { className: "feed-time" }, p.status));
    box.appendChild(row);
  });
}

async function renderCertificates(box) {
  const list = await api("/portal/certificates");
  if (!list.length) return box.appendChild(el("p", { className: "muted" }, "No certificates issued yet."));
  list.forEach((c) => {
    const row = el("div", { className: "feed-row" });
    row.append(el("div", { className: "feed-heading" }, c.course_title + " (" + c.code + ")"), el("span", { className: "feed-time" }, c.issued_at));
    box.appendChild(row);
  });
}

async function renderMessages(box) {
  const list = await api("/portal/messages");
  if (!list.length) return box.appendChild(el("p", { className: "muted" }, "Inbox is empty."));
  list.forEach((m) => {
    const row = el("div", { className: "feed-row" });
    const left = el("div");
    left.append(el("div", { className: "feed-heading" }, m.subject), el("div", { className: "feed-sub" }, m.sender_name + ": " + m.body));
    row.append(left, el("span", { className: "feed-time" }, m.created_at));
    box.appendChild(row);
  });
}


