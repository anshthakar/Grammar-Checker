// The editor: a plain textarea for typing (so the caret, selection, IME and
// undo are the browser's own), with a mirror behind it that draws the marks
// and an SVG layer above it that draws the relation behind a suggestion.

import { diff, mapPos } from "./changes.js";
import { Session } from "./session.js";

const SAMPLE = `# A note to the team

The **list** of items are on the desk. The dogs in the yard barks loudly. Walking down the street, the trees looked beautiful. There are several reason for this. We left early in order to catch the last train home.

- Mistakes were made.
- He only ate *three* apples.
`;

const RELATIONS = {
  nsubj: "subject", nsubjpass: "passive subject", csubj: "clause subject", expl: "“there”",
  attr: "attribute", dobj: "object", pobj: "object of preposition", prep: "preposition",
  pcomp: "preposition’s verb", agent: "doer (by …)", aux: "helping verb", auxpass: "passive helping verb",
  advcl: "adverbial clause", relcl: "relative clause", acl: "describing clause", mark: "subordinating word",
  advmod: "adverb", cc: "joining word", conj: "joined item", appos: "appositive", ccomp: "clause object",
  xcomp: "open clause", neg: "negation",
};
const STORE = { text: "grammar-checker:text", quality: "grammar-checker:quality" };
const DELAY = 350; // ms of quiet before checking

const $ = (id) => document.getElementById(id);
const ta = $("text"), mirror = $("mirror"), arcs = $("arcs"), margin = $("margin");
const status = $("status"), qualityBox = $("quality"), sheet = $("sheet");

const initial = localStorage.getItem(STORE.text) ?? SAMPLE;
ta.value = initial;
qualityBox.checked = localStorage.getItem(STORE.quality) === "1";
const session = new Session(initial);

let activeId = null;
let applying = false;
let inFlight = false;
let again = false;
let timer = null;
let lastError = null;

// ---- Typing ----------------------------------------------------------------

ta.addEventListener("input", () => {
  if (applying) return;
  const change = diff(session.text, ta.value, ta.selectionEnd);
  if (!change) return;
  session.edit(change);
  localStorage.setItem(STORE.text, session.text);
  render();
  schedule();
});

// The cursor entering a marked word opens its note.
document.addEventListener("selectionchange", () => {
  if (document.activeElement !== ta) return;
  const here = session.at(ta.selectionStart)[0];
  if ((here?.id ?? null) !== activeId) {
    activeId = here?.id ?? null;
    render();
  }
});

ta.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && event.altKey && activeId !== null) {
    event.preventDefault();
    apply(activeId);
  } else if (event.key === "Escape" && activeId !== null) {
    activeId = null;
    render();
  }
});

qualityBox.addEventListener("change", () => {
  localStorage.setItem(STORE.quality, qualityBox.checked ? "1" : "0");
  check();
});

window.addEventListener("resize", () => render());
document.fonts?.ready.then(() => render());

// ---- Checking ----------------------------------------------------------------

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(check, DELAY);
}

async function check() {
  clearTimeout(timer);
  if (inFlight) { again = true; return; }
  inFlight = true;
  setStatus(qualityBox.checked ? "Checking (with phrasing)…" : "Checking…");
  const { version, text } = session.checking();
  let data;
  try {
    const response = await fetch("/api/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version, text, quality: qualityBox.checked }),
    });
    data = await response.json();
    if (!response.ok) throw new Error(data.error ?? `The checker answered ${response.status}.`);
  } catch (error) {
    inFlight = false;
    setStatus(error instanceof TypeError
      ? "Can’t reach the checker. Is grammar-check --serve still running?"
      : error.message, true);
    return;
  }
  inFlight = false;
  lastError = data.quality_error;
  if (lastError) { qualityBox.checked = false; localStorage.setItem(STORE.quality, "0"); }
  if (!session.receive(data.version, data.findings)) again = true;
  if (activeId !== null && !session.suggestions.has(activeId)) {
    activeId = document.activeElement === ta ? session.at(ta.selectionStart)[0]?.id ?? null : null;
  }
  // A link like /#first opens the first suggestion: handy for demos and screenshots.
  if (location.hash === "#first" && activeId === null) activeId = session.list()[0]?.id ?? null;
  render();
  if (again) { again = false; check(); }
}

// ---- Applying a suggestion -------------------------------------------------

function apply(id) {
  const selection = [ta.selectionStart, ta.selectionEnd];
  const change = session.apply(id);
  if (!change) {
    setStatus("That suggestion no longer matches the text, so it was removed.", true);
    render();
    return;
  }
  // One native edit, so Ctrl+Z undoes it in one step and the browser keeps its history.
  applying = true;
  ta.focus();
  ta.setSelectionRange(change.from, change.to);
  const done = change.insert
    ? document.execCommand("insertText", false, change.insert)
    : document.execCommand("delete");
  if (!done || ta.value !== session.text) {
    ta.setRangeText(change.insert, change.from, change.to);
    if (ta.value !== session.text) ta.value = session.text; // last resort: never let them disagree
  }
  applying = false;
  // Put the caret back where it was, moved by the edit.
  ta.setSelectionRange(mapPos(change, selection[0], 1), mapPos(change, selection[1], 1));
  localStorage.setItem(STORE.text, session.text);
  activeId = null;
  render();
  schedule();
}

// ---- Drawing ---------------------------------------------------------------

let textNodes = []; // [{ node, start }] for locating characters in the mirror

function render() {
  const list = session.list();
  drawMirror(list);
  ta.style.height = "auto";
  ta.style.height = `${Math.max(ta.scrollHeight, mirror.scrollHeight)}px`;
  drawNotes(list);
  drawArcs(session.suggestions.get(activeId));
  summarise(list);
}

function drawMirror(list) {
  const text = session.text;
  syntaxRanges = findSyntax(text);
  // Boundaries where the set of covering suggestions changes.
  const points = new Set([0, text.length]);
  for (const s of list) { points.add(s.start); points.add(s.end); }
  const sorted = [...points].sort((a, b) => a - b);
  const fragment = document.createDocumentFragment();
  textNodes = [];
  for (let i = 0; i < sorted.length - 1; i++) {
    const [a, b] = [sorted[i], sorted[i + 1]];
    const covering = list.filter((s) => s.start <= a && b <= s.end && s.start < s.end);
    const node = document.createDocumentFragment();
    for (const [x, y, syntax] of pieces(a, b)) {
      const t = document.createTextNode(text.slice(x, y));
      textNodes.push({ node: t, start: x });
      if (syntax) {
        const dim = document.createElement("span");
        dim.className = "syntax";
        dim.append(t);
        node.append(dim);
      } else node.append(t);
    }
    if (covering.length === 0) { fragment.append(node); continue; }
    const top = covering.reduce((x, y) => (rank(y) > rank(x) ? y : x));
    const span = document.createElement("span");
    span.className = `mark ${top.severity} ${top.source}${covering.some((s) => s.id === activeId) ? " active" : ""}`;
    span.dataset.ids = covering.map((s) => s.id).join(" ");
    span.append(node);
    fragment.append(span);
  }
  fragment.append(document.createTextNode("​")); // keeps a final empty line measurable
  mirror.replaceChildren(fragment);
}

/** Split text[a:b] into runs, marking which are Markdown syntax (drawn dimmer). */
function pieces(a, b) {
  const out = [];
  let at = a;
  for (const [x, y] of syntaxRanges) {
    if (y <= at || x >= b) continue;
    if (x > at) out.push([at, x, false]);
    out.push([Math.max(x, at), Math.min(y, b), true]);
    at = Math.min(y, b);
  }
  if (at < b) out.push([at, b, false]);
  return out;
}

let syntaxRanges = [];
const SYNTAX = /^(\s{0,3}(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>\s?))|(\*\*|__|~~|(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*])|`+|!?\[|\]\([^)\s]*\)|\\(?=[\\`*_{}\[\]()#+\-.!~]))/gm;

function findSyntax(text) {
  const ranges = [];
  for (const m of text.matchAll(SYNTAX)) ranges.push([m.index, m.index + m[0].length]);
  return ranges;
}

function rank(s) {
  return { error: 3, warning: 2, suggestion: 1 }[s.severity] + (s.source === "rule" ? 0.5 : 0);
}

/** Client rects for text[start:end] in the mirror, relative to the sheet. */
function rects(start, end) {
  const range = document.createRange();
  const locate = (pos) => {
    let hit = textNodes[0];
    for (const t of textNodes) { if (t.start <= pos) hit = t; else break; }
    return [hit.node, Math.min(pos - hit.start, hit.node.length)];
  };
  if (!textNodes.length) return [];
  range.setStart(...locate(start));
  range.setEnd(...locate(Math.max(start, end)));
  const origin = sheet.getBoundingClientRect();
  return [...range.getClientRects()]
    .filter((r) => r.width > 0)
    .map((r) => ({ left: r.left - origin.left, top: r.top - origin.top, right: r.right - origin.left, bottom: r.bottom - origin.top }));
}

function drawNotes(list) {
  margin.replaceChildren();
  if (list.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = session.text.trim() ? "No issues found." : "Suggestions appear here as you write.";
    margin.append(empty);
    return;
  }
  const narrow = matchMedia("(max-width: 52rem)").matches;
  let floor = 0;
  for (const s of list) {
    const note = makeNote(s);
    margin.append(note);
    if (narrow) continue;
    const first = rects(s.start, s.end)[0];
    const want = first ? first.top - 2 : floor;
    const top = Math.max(want, floor);
    note.style.top = `${top}px`;
    floor = top + note.offsetHeight + 6;
  }
  margin.style.minHeight = narrow ? "" : `${floor}px`;
}

function makeNote(s) {
  const note = document.createElement("section");
  note.className = `note ${s.severity}${s.id === activeId ? " active" : ""}`;
  note.setAttribute("aria-label", `${s.title}: ${s.quote}`);

  const head = document.createElement("button");
  head.className = "head";
  head.type = "button";
  head.setAttribute("aria-expanded", String(s.id === activeId));
  const title = document.createElement("span");
  title.className = "title";
  title.textContent = s.title;
  const quote = document.createElement("span");
  quote.className = "quote";
  quote.textContent = ` “${shorten(s.quote)}”`;
  head.append(title, quote);
  head.addEventListener("click", () => {
    activeId = activeId === s.id ? null : s.id;
    if (activeId !== null) { ta.focus({ preventScroll: true }); ta.setSelectionRange(s.start, s.start); }
    render();
  });
  note.append(head);

  const body = document.createElement("div");
  body.className = "body";
  const message = document.createElement("p");
  message.className = "message";
  message.textContent = s.message;
  body.append(message);

  const actions = document.createElement("div");
  actions.className = "actions";
  if (s.edits.length) {
    const apply_ = document.createElement("button");
    apply_.className = "apply";
    apply_.type = "button";
    const preview = previewOf(s);
    apply_.append("Apply");
    if (preview) {
      const ins = document.createElement("ins");
      ins.textContent = ` “${preview}”`;
      apply_.append(ins);
    }
    apply_.addEventListener("click", () => apply(s.id));
    actions.append(apply_);
  }
  const dismiss = document.createElement("button");
  dismiss.type = "button";
  dismiss.textContent = "Dismiss";
  dismiss.addEventListener("click", () => {
    session.dismiss(s.id);
    activeId = null;
    ta.focus({ preventScroll: true });
    render();
  });
  actions.append(dismiss);
  body.append(actions);
  body.append(explain(s));
  note.append(body);
  return note;
}

function previewOf(s) {
  if (s.edits.length !== 1) return "";
  const e = s.edits[0];
  return e.insert ? shorten(e.insert, 24) : "";
}

function shorten(text, max = 34) {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}

/** The evidence, in words. */
function explain(s) {
  const list = document.createElement("ul");
  list.className = "why";
  list.setAttribute("aria-label", "Why");
  for (const e of s.evidence) {
    const item = document.createElement("li");
    const words = (t) => Object.assign(document.createElement("span"), { className: "words", textContent: t });
    const quiet = (t, c = "relation") => Object.assign(document.createElement("span"), { className: c, textContent: t });
    if (e.kind === "arc") {
      const name = RELATIONS[e.relation] ? `${RELATIONS[e.relation]} (${e.relation})` : e.relation;
      item.append(words(e.text), " is the ", quiet(name), " of ", words(e.head), ": ", e.note);
    } else if (e.kind === "score") {
      item.append(words(e.text), " ", quiet(e.relation, "number"), ": ", e.note);
    } else if (e.kind === "lexicon") {
      item.append(words(e.text), " found in ", quiet(e.relation), ": ", e.note);
    } else {
      item.append(words(e.text), " ", quiet(`[${e.relation}]`), ": ", e.note);
    }
    list.append(item);
  }
  return list;
}

const SVG = "http://www.w3.org/2000/svg";

/** Draw each dependency relation in the evidence as an arc from word to head. */
function drawArcs(s) {
  arcs.replaceChildren();
  if (!s) return;
  const drawn = [];
  for (const e of s.evidence) {
    if (e.kind !== "arc" || e.head_start == null || e.start === e.head_start) continue;
    const from = rects(e.start, e.end)[0];
    const to = rects(e.head_start, e.head_end)[0];
    if (from && to) drawn.push({ e, from, to, x1: (from.left + from.right) / 2, x2: (to.left + to.right) / 2 });
  }
  // An arc that spans another goes above it, so their labels never collide.
  const width = (a) => Math.abs(a.x2 - a.x1);
  drawn.sort((a, b) => width(a) - width(b));
  for (const [i, a] of drawn.entries()) {
    const [lo, hi] = [Math.min(a.x1, a.x2), Math.max(a.x1, a.x2)];
    a.level = 1 + Math.max(0, ...drawn.slice(0, i)
      .filter((b) => Math.min(b.x1, b.x2) >= lo - 30 && Math.max(b.x1, b.x2) <= hi + 30 && Math.abs(b.from.top - a.from.top) < 4)
      .map((b) => b.level));
  }
  for (const { e, from, to, x1, x2, level } of drawn) {
    const y1 = from.top + 4, y2 = to.top + 4;
    const peak = Math.min(y1, y2) - 4 - 13 * level;
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", `M ${x1} ${y1} C ${x1} ${peak}, ${x2} ${peak}, ${x2} ${y2}`);
    path.setAttribute("class", s.severity);
    arcs.append(path);
    const length = path.getTotalLength();
    path.style.setProperty("--length", `${length}`);
    // Arrowhead at the head word: the relation points from dependent to head.
    const tip = document.createElementNS(SVG, "path");
    tip.setAttribute("d", `M ${x2 - 4} ${y2 - 6} L ${x2} ${y2} L ${x2 + 4} ${y2 - 6}`);
    tip.setAttribute("class", `tick ${s.severity}`);
    tip.style.setProperty("--length", "16");
    arcs.append(tip);
    const label = document.createElementNS(SVG, "text");
    label.setAttribute("x", `${(x1 + x2) / 2}`);
    label.setAttribute("y", `${peak + 3}`);
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("class", s.severity);
    label.textContent = e.relation;
    arcs.append(label);
  }
}

function summarise(list) {
  if (lastError) { setStatus(lastError, true); return; }
  if (inFlight) return;
  const count = (sev) => list.filter((s) => s.severity === sev).length;
  const parts = [["error", count("error")], ["warning", count("warning")], ["suggestion", count("suggestion")]]
    .filter(([, n]) => n)
    .map(([name, n]) => `${n} ${name}${n === 1 ? "" : "s"}`);
  setStatus(parts.length ? parts.join(", ") : session.text.trim() ? "No issues found" : "");
}

function setStatus(text, problem = false) {
  status.textContent = text;
  status.classList.toggle("problem", problem);
}

render();
check();
