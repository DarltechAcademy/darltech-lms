let mode = "login";
let courseId = null;
let lessons = [];
let lessonId = null;
const DONE_KEY = "darltech_done_v1";
const STREAK_KEY = "darltech_streak_v1";

const $ = (id) => document.getElementById(id);

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window._t);
  window._t = setTimeout(() => el.classList.add("hidden"), 4500);
}

function getDone() {
  try {
    return new Set(JSON.parse(localStorage.getItem(DONE_KEY) || "[]"));
  } catch {
    return new Set();
  }
}

function updateStreak() {
  const today = new Date().toISOString().slice(0, 10);
  let s = { count: 1, last: today };
  try {
    const prev = JSON.parse(localStorage.getItem(STREAK_KEY) || "null");
    if (prev && prev.last) {
      const days = Math.round((new Date(today) - new Date(prev.last)) / 86400000);
      s = days === 0 ? prev : { count: days === 1 ? prev.count + 1 : 1, last: today };
    }
  } catch {}
  localStorage.setItem(STREAK_KEY, JSON.stringify(s));
  $("streak-pill").textContent = "Day " + s.count + " streak";
}

function updateStats() {
  const n = getDone().size;
  $("stat-done").textContent = n;
  $("overall-bar").style.width = Math.min(100, n * 10) + "%";
  $("overall-label").textContent = n + " lesson(s) completed";
}

function setMode(next) {
  mode = next;
  $("tab-login").classList.toggle("active", mode === "login");
  $("tab-signup").classList.toggle("active", mode === "signup");
  $("name-wrap").classList.toggle("hidden", mode !== "signup");
  $("auth-btn").textContent = mode === "signup" ? "Create Account" : "Log In";
}

async function submitAuth() {
  const url = mode === "signup" ? "/auth/signup" : "/auth/login";
  const body = { email: $("email").value, password: $("password").value };
  if (mode === "signup") body.full_name = $("full_name").value;
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const d = await r.json();
  if (r.ok) { window.location.href = d.role === "admin" ? "/admin" : "/dashboard"; return; }
  toast(d.detail || "Sign-in failed");
}

async function logout() {
  await fetch("/auth/logout", { method: "POST" });
  $("classroom-card").classList.add("hidden");
  toast("Signed out");
  refresh();
}

async function refresh() {
  const r = await fetch("/auth/me");
  if (r.ok) {
    const u = await r.json();
    $("auth-box").classList.add("hidden");
    $("welcome-box").classList.remove("hidden");
    $("welcome-name").textContent = "Welcome, " + u.full_name;
    $("welcome-meta").textContent = u.email + " · " + u.role.toUpperCase();
    $("logout-btn").classList.remove("hidden");
    if ($("admin-card")) $("admin-card").classList.toggle("hidden", u.role !== "admin");
  } else {
    $("auth-box").classList.remove("hidden");
    $("welcome-box").classList.add("hidden");
    $("logout-btn").classList.add("hidden");
    if ($("admin-card")) $("admin-card").classList.add("hidden");
  }
  updateStats();
  loadCourses();
}

async function loadCourses() {
  const r = await fetch("/courses");
  const list = await r.json();
  $("stat-courses").textContent = list.length;
  const grid = $("courses");
  grid.innerHTML = "";
  if (!list.length) {
    grid.innerHTML = '<p class="muted">No courses yet. Sign in as admin to create one.</p>';
    return;
  }
  list.forEach((c) => {
    const el = document.createElement("div");
    el.className = "course";
    const head = document.createElement("div");
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = c.cohort + " · #" + c.id;
    const title = document.createElement("h3");
    title.style.margin = "8px 0 4px";
    title.textContent = c.title;
    const price = document.createElement("div");
    price.className = "price";
    price.textContent = "\u20A6" + Number(c.required_fee_naira).toLocaleString();
    head.append(badge, title, price);

    const actions = document.createElement("div");
    actions.className = "row";
    const payBtn = document.createElement("button");
    payBtn.className = "btn";
    payBtn.textContent = "Pay Balance";
    payBtn.onclick = () => startPay(c.id);
    const openBtn = document.createElement("button");
    openBtn.className = "btn alt";
    openBtn.textContent = "Open Class";
    openBtn.onclick = () => openCourse(c.id, c.title);
    actions.append(payBtn, openBtn);

    el.append(head, actions);
    grid.appendChild(el);
  });
}

async function startPay(id) {
  const r = await fetch("/courses/" + id + "/pay", { method: "POST" });
  const d = await r.json();
  if (d.authorization_url) window.location.href = d.authorization_url;
  else toast(d.message || d.detail || "Log in first");
}

async function openCourse(id, title) {
  const r = await fetch("/courses/" + id + "/lessons");
  const d = await r.json();
  if (!r.ok) return toast(d.detail || "Complete payment to unlock");
  courseId = id;
  lessons = d;
  lessonId = d.length ? d[0].id : null;
  $("classroom-card").classList.remove("hidden");
  $("class-title").textContent = title;
  renderPlaylist();
  if (d.length) playLesson(d[0]);
}

function renderPlaylist() {
  const done = getDone();
  const box = $("playlist");
  box.innerHTML = "";
  let count = 0;
  $("done-btn").classList.toggle("hidden", !lessons.length);
  if (!lessons.length) box.innerHTML = '<p class="muted">No videos uploaded yet.</p>';
  lessons.forEach((l, i) => {
    const ok = done.has(courseId + ":" + l.id);
    if (ok) count++;
    const b = document.createElement("button");
    b.className = "lesson" + (l.id === lessonId ? " active" : "") + (ok ? " done" : "");
    b.textContent = (i + 1) + ". " + l.title + (ok ? " ✓" : "");
    b.onclick = () => playLesson(l);
    box.appendChild(b);
  });
  const pct = lessons.length ? Math.round((count / lessons.length) * 100) : 0;
  $("course-bar").style.width = pct + "%";
  $("course-progress").textContent = count + " of " + lessons.length + " done (" + pct + "%)";
  const curDone = lessonId && done.has(courseId + ":" + lessonId);
  $("done-btn").textContent = curDone ? "Completed (Undo)" : "Mark Lesson Complete";
}

function playLesson(l) {
  lessonId = l.id;
  const v = $("player");
  v.src = l.stream_url;
  $("now-playing").textContent = "Playing: " + l.title;
  v.play().catch(() => {});
  renderPlaylist();
}

function toggleDone() {
  if (!courseId || !lessonId) return;
  const done = getDone();
  const k = courseId + ":" + lessonId;
  if (done.has(k)) done.delete(k);
  else done.add(k);
  localStorage.setItem(DONE_KEY, JSON.stringify(Array.from(done)));
  updateStats();
  renderPlaylist();
}

async function createCourse() {
  const fd = new FormData();
  fd.append("title", $("c-title").value);
  fd.append("cohort", $("c-cohort").value);
  fd.append("required_fee_naira", $("c-fee").value);
  const logoInput = $("c-logo");
  if (logoInput && logoInput.files[0]) {
    fd.append("logo", logoInput.files[0]);
  }
  const r = await fetch("/admin/courses", { method: "POST", body: fd });
  const d = await r.json();
  toast(r.ok ? "Created #" + d.id + ": " + d.title : d.detail);
  loadCourses();
}

async function uploadVideo() {
  const cid = $("v-course-id").value;
  const file = $("v-file").files[0];
  if (!cid || !file) return toast("Enter Course ID and pick a video");
  const fd = new FormData();
  fd.append("title", $("v-title").value);
  fd.append("video", file);
  const r = await fetch("/admin/courses/" + cid + "/lessons", { method: "POST", body: fd });
  const d = await r.json();
  toast(r.ok ? "Uploaded: " + d.title : d.detail);
}

async function creditDeposit() {
  const r = await fetch("/admin/enrollments/credit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      student_email: $("cr-email").value,
      course_id: Number($("cr-course-id").value),
      amount_naira: Number($("cr-amount").value),
    }),
  });
  const d = await r.json();
  toast(r.ok ? "Credited! Balance left: \u20A6" + d.balance_naira.toLocaleString() : d.detail);
}

async function transferCourse() {
  const r = await fetch("/admin/enrollments/transfer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      student_email: $("tr-email").value,
      from_course_id: Number($("tr-from").value),
      to_course_id: Number($("tr-to").value),
    }),
  });
  const d = await r.json();
  toast(r.ok ? "Transferred \u20A6" + d.moved_naira.toLocaleString() : d.detail);
}

updateStreak();
refresh();
async function createAssignment() {
  const r = await fetch("/portal/admin/assignments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      course_id: Number($("a-course-id").value),
      title: $("a-title").value,
      instructions: $("a-desc").value,
      due_date: $("a-due").value || "TBD",
    }),
  });
  const d = await r.json();
  toast(r.ok ? "Assignment #" + d.id + " published" : (d.detail || "Failed"));
}

async function createQuiz() {
  const options = $("q-opts").value.split(",").map((s) => s.trim()).filter(Boolean);
  const r = await fetch("/portal/admin/quizzes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      course_id: Number($("q-course-id").value),
      question: $("q-text").value,
      options: options,
      correct_index: Number($("q-ans").value),
    }),
  });
  const d = await r.json();
  toast(r.ok ? "Quiz #" + d.id + " published" : (d.detail || "Failed"));
}

async function sendAdminMessage() {
  const email = $("m-email").value.trim();
  const r = await fetch("/portal/admin/messages", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      recipient_email: email || null,
      subject: $("m-sub").value,
      body: $("m-body").value,
    }),
  });
  const d = await r.json();
  toast(r.ok ? "Message #" + d.id + " sent" : (d.detail || "Failed"));
}

async function issueCert() {
  const uid = Number($("cert-uid").value);
  const cid = Number($("cert-cid").value);
  const r = await fetch("/portal/admin/certificates/" + uid + "/" + cid, { method: "POST" });
  const d = await r.json();
  toast(r.ok ? "Certificate issued: " + d.code : (d.detail || "Failed"));
}

async function loadStudentsTable() {
  const tbody = $("students-tbody");
  if (!tbody) return;
  const r = await fetch("/portal/admin/students");
  if (!r.ok) return;
  const rows = await r.json();
  tbody.innerHTML = "";
  rows.forEach((s) => {
    const tr = document.createElement("tr");
    tr.style.borderBottom = "1px solid #f1f5f9";
    [
      "#" + s.id,
      s.full_name,
      s.email,
      s.role,
      "\u20A6" + Number(s.paid_naira).toLocaleString(),
      s.enrollments,
    ].forEach((val) => {
      const td = document.createElement("td");
      td.style.padding = "8px";
      td.textContent = val;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

loadStudentsTable();

