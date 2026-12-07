'use strict';

/* ------------------------------------------------------------
   Answer Checker: frontend logic

   MOCK MODE: while USE_MOCK is true, results are generated in the
   browser so you can build and test the UI without a backend.
   USE_MOCK is now false, so the page talks to the Flask backend.

   The backend should expose:
     POST {API_BASE}/api/check   (multipart/form-data)
       fields: subject, exam, total, qcount, rubric, threshold
               scripts (one or more files)
     and respond with JSON:
       {
         "results": [
           {
             "name": "Aarav Sen",
             "roll": "Roll 01",
             "questions": [
               { "no": 1, "max": 10, "awarded": 8,
                 "confidence": 0.91,
                 "text": "text read from the handwriting",
                 "expected": "model answer for this question" }
             ]
           }
         ]
       }
   ------------------------------------------------------------ */

const CONFIG = {
  USE_MOCK: false,   // set to true to try the page without the backend
  API_BASE: 'http://localhost:5000',
};

const STAGE_MS = 700;
const STAGE_COUNT = 6;

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, n));
const rand = (lo, hi) => lo + Math.random() * (hi - lo);

const state = {
  files: [],      // { name, size, file?, sample? }
  results: [],
  exam: null,
  filter: 'all',
  openIndex: null,
};

/* ---------- Helpers ---------- */

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

function formatSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function prettyName(filename) {
  return filename
    .replace(/\.[^.]+$/, '')
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

let toastTimer;
function toast(message) {
  const el = $('#toast');
  el.textContent = message;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 3200);
}

/* ---------- Views ---------- */

function switchView(name) {
  $$('.view').forEach((v) => {
    const active = v.id === `view-${name}`;
    v.classList.toggle('active', active);
    v.hidden = !active;
  });
  $$('.nav-btn').forEach((b) => {
    if (b.dataset.view === name) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  });
  window.scrollTo({ top: 0 });
}

document.addEventListener('click', (e) => {
  const trigger = e.target.closest('[data-view]');
  if (trigger) switchView(trigger.dataset.view);
});

/* ---------- Upload ---------- */

const dropzone = $('#dropzone');
const fileInput = $('#file-input');

function addFiles(fileList) {
  for (const f of fileList) {
    if (!/\.(jpe?g|png|pdf)$/i.test(f.name)) {
      toast(`${f.name} was skipped. Use JPG, PNG or PDF.`);
      continue;
    }
    if (f.size > 25 * 1024 * 1024) {
      toast(`${f.name} is larger than 25 MB.`);
      continue;
    }
    const duplicate = state.files.some((x) => x.name === f.name && x.size === f.size);
    if (!duplicate) state.files.push({ name: f.name, size: f.size, file: f });
  }
  renderFiles();
}

function renderFiles() {
  const list = $('#file-list');
  list.innerHTML = '';
  state.files.forEach((f, i) => {
    const li = document.createElement('li');
    li.innerHTML = `
      <span class="fname">${escapeHtml(f.name)}</span>
      <span class="fsize">${formatSize(f.size)}</span>
      <button type="button" aria-label="Remove ${escapeHtml(f.name)}" data-remove="${i}">&#10005;</button>`;
    list.appendChild(li);
  });
}

$('#file-list').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-remove]');
  if (!btn) return;
  state.files.splice(Number(btn.dataset.remove), 1);
  renderFiles();
});

fileInput.addEventListener('change', () => {
  addFiles(fileInput.files);
  fileInput.value = '';
});

['dragenter', 'dragover'].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add('dragover'); }));
['dragleave', 'drop'].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove('dragover'); }));
dropzone.addEventListener('drop', (e) => addFiles(e.dataTransfer.files));

/* ---------- Sample data ---------- */

const SAMPLE_STUDENTS = [
  'Aarav Sen', 'Ishita Roy', 'Rohan Das', 'Meera Ghosh',
  'Kabir Dutta', 'Ananya Basu', 'Sourav Paul', 'Tanvi Mitra',
];

$('#sample-btn').addEventListener('click', () => {
  state.files = SAMPLE_STUDENTS.map((n) => ({
    name: `${n.toLowerCase().replace(' ', '_')}.pdf`,
    size: Math.round(rand(300, 1800) * 1024),
    sample: true,
  }));
  if (!$('#subject').value.trim()) $('#subject').value = 'Data Structures';
  if (!$('#exam').value.trim()) $('#exam').value = 'Semester 5 internal';
  if (!$('#rubric').value.trim()) {
    $('#rubric').value = [
      'Q1: Defines a stack and states LIFO order',
      'Q2: Explains push and pop with an example',
      'Q3: Compares array and linked-list implementation',
      'Q4: Gives two real-world uses of a stack',
    ].join('\n');
  }
  renderFiles();
  toast('Sample scripts added.');
});

/* ---------- Form ---------- */

const threshold = $('#threshold');
threshold.addEventListener('input', () => {
  $('#threshold-out').textContent = `${threshold.value}%`;
});

function readExam() {
  return {
    subject: $('#subject').value.trim(),
    exam: $('#exam').value.trim(),
    total: Number($('#total').value),
    qcount: Number($('#qcount').value),
    rubric: $('#rubric').value.trim(),
    threshold: Number(threshold.value) / 100,
  };
}

function validate(exam) {
  if (!exam.subject) return 'Enter the subject name.';
  if (!(exam.total >= 1)) return 'Total marks must be at least 1.';
  if (!(exam.qcount >= 1)) return 'Add at least one question.';
  if (state.files.length === 0) return 'Add at least one scanned script.';
  if (!exam.rubric) return 'Add the model answer so scripts can be marked.';
  return '';
}

$('#check-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const exam = readExam();
  const error = validate(exam);
  $('#form-error').textContent = error;
  if (error) return;

  setBusy(true);
  try {
    const raw = await runPipeline(exam);
    state.exam = exam;
    state.results = raw.map((r) => ({ ...r, verified: false }));
    state.filter = 'all';
    renderResults();
    switchView('results');
    toast(`Checked ${state.results.length} script${state.results.length === 1 ? '' : 's'}.`);
  } catch (err) {
    console.error(err);
    $('#form-error').textContent =
      err.userMessage || 'Could not reach the backend. Start it with "python app.py" and try again.';
    $('#pipeline-status').textContent = 'Something went wrong.';
  } finally {
    setBusy(false);
  }
});

function setBusy(busy) {
  const btn = $('#start-btn');
  btn.disabled = busy;
  btn.textContent = busy ? 'Checking...' : 'Start checking';
}

/* ---------- Pipeline animation ---------- */

function setStage(i, status) {
  const li = $$('#stages li')[i];
  if (!li) return;
  li.classList.remove('active', 'done');
  if (status) li.classList.add(status);
}

function updateBar(done) {
  $('#bar').style.width = `${(done / STAGE_COUNT) * 100}%`;
  $('.bar').setAttribute('aria-valuenow', String(done));
}

async function runPipeline(exam) {
  $$('#stages li').forEach((_, i) => setStage(i, null));
  updateBar(0);
  $('#pipeline-status').textContent = `Checking ${state.files.length} script${state.files.length === 1 ? '' : 's'}...`;

  let current = 0;
  setStage(0, 'active');
  const ticker = setInterval(() => {
    if (current < STAGE_COUNT - 1) {
      setStage(current, 'done');
      current += 1;
      setStage(current, 'active');
      updateBar(current);
    }
  }, STAGE_MS);

  try {
    const results = await analyzeScripts(exam, state.files);
    clearInterval(ticker);
    for (let i = 0; i < STAGE_COUNT; i += 1) setStage(i, 'done');
    updateBar(STAGE_COUNT);
    $('#pipeline-status').textContent = 'All scripts checked.';
    await sleep(600);
    return results;
  } finally {
    clearInterval(ticker);
  }
}

/* ---------- Backend call (or mock) ---------- */

/* An error whose message is safe and useful to show to the teacher. */
function serverError(message) {
  const err = new Error(message);
  err.userMessage = message;
  return err;
}

async function analyzeScripts(exam, files) {
  if (CONFIG.USE_MOCK) {
    await sleep(STAGE_MS * STAGE_COUNT + 400);
    return files.map((f, i) => mockResult(f, i, exam));
  }

  const body = new FormData();
  body.append('subject', exam.subject);
  body.append('exam', exam.exam);
  body.append('total', exam.total);
  body.append('qcount', exam.qcount);
  body.append('rubric', exam.rubric);
  body.append('threshold', exam.threshold);
  const real = files.filter((f) => f.file);
  if (real.length === 0) {
    throw serverError('Sample scripts only work in mock mode. Upload real JPG, PNG or PDF files.');
  }
  real.forEach((f) => body.append('scripts', f.file));

  const res = await fetch(`${CONFIG.API_BASE}/api/check`, { method: 'POST', body });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw serverError(data.error || `The server replied with an error (${res.status}).`);
  return data.results;
}

/* Placeholder answers used only in mock mode. */
const MOCK_ANSWERS = [
  { t: 'A stack is a linear data structure that follows LIFO, so the last element pushed is the first one popped.', q: 0.95, c: 0.93 },
  { t: 'Stack is a data structure where insertion and deletion take place at one end only, called the top.', q: 0.8, c: 0.88 },
  { t: 'In a stack we push to add an item and pop to remove it. Example: pushing 5 then 9 and popping returns 9.', q: 0.9, c: 0.91 },
  { t: 'Stack works like a queue where the first element added comes out first.', q: 0.3, c: 0.82 },
  { t: 'An array stack has fixed size but a linked list stack can grow, because nodes are created [unclear] as needed.', q: 0.7, c: 0.58 },
  { t: 'Undo in editors and checking balanced brackets both use a [unclear] stack.', q: 0.75, c: 0.52 },
];

function mockResult(file, index, exam) {
  const lines = exam.rubric.split('\n').map((l) => l.trim()).filter(Boolean);
  const base = Math.floor(exam.total / exam.qcount);

  const questions = Array.from({ length: exam.qcount }, (_, q) => {
    const max = q === exam.qcount - 1 ? exam.total - base * (exam.qcount - 1) : base;
    const pick = MOCK_ANSWERS[Math.floor(Math.random() * MOCK_ANSWERS.length)];
    const line = lines[q] || '';
    return {
      no: q + 1,
      max,
      awarded: Math.round(max * clamp(pick.q + rand(-0.1, 0.1), 0, 1)),
      confidence: clamp(pick.c + rand(-0.05, 0.05), 0.2, 0.99),
      text: pick.t,
      expected: line.replace(/^Q?\d+\s*[:.)-]\s*/i, ''),
    };
  });

  return {
    name: prettyName(file.name),
    roll: `Roll ${String(index + 1).padStart(2, '0')}`,
    questions,
  };
}

/* ---------- Derived values ---------- */

const totalMarks = (r) => r.questions.reduce((s, q) => s + Number(q.awarded || 0), 0);
const lowestConfidence = (r) => Math.min(...r.questions.map((q) => q.confidence));

function statusOf(r) {
  if (r.verified) return 'verified';
  return lowestConfidence(r) < state.exam.threshold ? 'review' : 'approved';
}

const STATUS_LABEL = { approved: 'Ready', review: 'Needs review', verified: 'Checked by you' };

function confLevel(c) {
  if (c >= 0.85) return 'hi';
  if (c >= 0.7) return 'mid';
  return 'lo';
}

/* ---------- Results ---------- */

function renderResults() {
  const rs = state.results;
  $('#results-empty').hidden = rs.length > 0;
  $('#results-content').hidden = rs.length === 0;
  if (rs.length === 0) return;

  const exam = state.exam;
  $('#results-sub').textContent = [exam.subject, exam.exam].filter(Boolean).join(', ');

  const avg = rs.reduce((s, r) => s + totalMarks(r), 0) / rs.length;
  const review = rs.filter((r) => statusOf(r) === 'review').length;

  $('#tiles').innerHTML = `
    <div class="tile t-sky"><b>${rs.length}</b><span>Scripts checked</span></div>
    <div class="tile t-sun"><b>${avg.toFixed(1)}<small> / ${exam.total}</small></b><span>Average marks</span></div>
    <div class="tile t-mint"><b>${rs.length - review}</b><span>Ready to release</span></div>
    <div class="tile t-coral"><b>${review}</b><span>Need your review</span></div>`;

  const badge = $('#review-badge');
  badge.textContent = review;
  badge.hidden = review === 0;

  $$('.pill-tabs button').forEach((b) =>
    b.setAttribute('aria-pressed', String(b.dataset.filter === state.filter)));

  const rows = rs
    .map((r, i) => ({ r, i, st: statusOf(r) }))
    .filter(({ st }) =>
      state.filter === 'all' ||
      (state.filter === 'review' && st === 'review') ||
      (state.filter === 'approved' && st !== 'review'));

  $('#results-body').innerHTML = rows.length
    ? rows.map(({ r, i, st }) => {
      const low = lowestConfidence(r);
      return `
        <tr>
          <td><div class="sname">${escapeHtml(r.name)}</div><div class="sroll">${escapeHtml(r.roll)}</div></td>
          <td class="marks">${totalMarks(r)}<small> / ${exam.total}</small></td>
          <td><div class="conf"><div class="meter"><i class="${confLevel(low)}" style="width:${Math.round(low * 100)}%"></i></div><span>${Math.round(low * 100)}%</span></div></td>
          <td><span class="status st-${st}">${STATUS_LABEL[st]}</span></td>
          <td><button class="btn" type="button" data-open="${i}">${st === 'review' ? 'Review answers' : 'View answers'}</button></td>
        </tr>`;
    }).join('')
    : '<tr><td colspan="5">No scripts in this filter.</td></tr>';
}

$('.pill-tabs').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-filter]');
  if (!btn) return;
  state.filter = btn.dataset.filter;
  renderResults();
});

$('#results-body').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-open]');
  if (btn) openReview(Number(btn.dataset.open));
});

/* ---------- Review dialog ---------- */

const dialog = $('#review-dialog');

function openReview(index) {
  state.openIndex = index;
  const r = state.results[index];
  const exam = state.exam;

  $('#review-title').textContent = r.name;
  $('#review-sub').textContent = `${r.roll}, ${exam.subject}`;

  $('#review-body').innerHTML = r.questions.map((q, qi) => {
    const low = q.confidence < exam.threshold;
    return `
    <section class="qblock${low ? ' low' : ''}">
      <div class="qtop">
        <h3>Question ${q.no}</h3>
        <span class="status ${low ? 'st-review' : 'st-approved'}">${Math.round(q.confidence * 100)}% confident</span>
      </div>
      <p class="qlabel">Read from the handwriting</p>
      <p class="ocr">${escapeHtml(q.text)}</p>
      ${q.expected ? `<p class="qlabel">Model answer</p><p class="expected">${escapeHtml(q.expected)}</p>` : ''}
      <div class="qmarks">
        <label for="mark-${qi}"><strong>Marks</strong></label>
        <input id="mark-${qi}" type="number" min="0" max="${q.max}" step="0.5" value="${q.awarded}" data-q="${qi}">
        <span>out of ${q.max}</span>
        ${low ? '<span class="lownote">Low confidence. Check this answer against the scan.</span>' : ''}
      </div>
    </section>`;
  }).join('');

  updateDialogTotal();
  dialog.showModal();
}

function updateDialogTotal() {
  const r = state.results[state.openIndex];
  $('#review-total').textContent = `Total: ${totalMarks(r)} / ${state.exam.total}`;
}

$('#review-body').addEventListener('input', (e) => {
  const input = e.target.closest('input[data-q]');
  if (!input) return;
  const q = state.results[state.openIndex].questions[Number(input.dataset.q)];
  q.awarded = clamp(Number(input.value) || 0, 0, q.max);
  updateDialogTotal();
});

$('#dlg-approve').addEventListener('click', () => {
  const r = state.results[state.openIndex];
  r.verified = true;
  dialog.close();
  renderResults();
  toast(`Marks approved for ${r.name}.`);
});

['#dlg-close', '#dlg-cancel'].forEach((sel) =>
  $(sel).addEventListener('click', () => {
    dialog.close();
    renderResults();
  }));

/* ---------- Export ---------- */

function csvCell(v) {
  const s = String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

$('#export-btn').addEventListener('click', () => {
  if (!state.results.length) {
    toast('Nothing to download yet.');
    return;
  }
  const rows = [['Student', 'Roll', 'Marks', 'Total', 'Lowest confidence', 'Status']];
  state.results.forEach((r) => {
    rows.push([
      r.name, r.roll, totalMarks(r), state.exam.total,
      `${Math.round(lowestConfidence(r) * 100)}%`, STATUS_LABEL[statusOf(r)],
    ]);
  });
  const csv = rows.map((row) => row.map(csvCell).join(',')).join('\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `${(state.exam.subject || 'results').replace(/\s+/g, '-').toLowerCase()}-results.csv`;
  a.click();
  URL.revokeObjectURL(url);
});

/* ---------- Init ---------- */

renderResults();
