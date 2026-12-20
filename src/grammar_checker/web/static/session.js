// Keeps suggestions attached to the right words while the text keeps changing.
//
// Every check is tied to a version of the text. When its results arrive, the
// text may have moved on, so each suggestion is carried through the changes
// made since. A suggestion is dropped, never misplaced, when any of its words,
// the words its explanation points at, or the words its edit replaces have
// been changed. Before a suggestion is applied, the text it expects is
// checked again.

import { applyChange, combine, mapRange } from "./changes.js";

const MAX_HISTORY = 1000;

export class Session {
  constructor(text = "") {
    this.text = text;
    this.version = 0;
    this.history = []; // history[i] turned version (base + i) into (base + i + 1)
    this.base = 0;
    this.snapshots = new Map([[0, text]]); // texts of versions with checks in flight
    this.suggestions = new Map();
    this.dismissed = new Set();
    this.nextId = 1;
  }

  /** Record that `version` was sent to be checked. */
  checking() {
    this.snapshots.set(this.version, this.text);
    return { version: this.version, text: this.text };
  }

  /** The person edited the text. */
  edit(change) {
    if (!change) return;
    const before = this.text;
    this.text = applyChange(before, change);
    this.version++;
    this.history.push(change);
    if (this.history.length > MAX_HISTORY) {
      this.history.shift();
      this.base++;
      for (const v of this.snapshots.keys()) if (v < this.base) this.snapshots.delete(v);
    }
    for (const [id, s] of this.suggestions) {
      const moved = carry(s, change, before);
      if (moved) this.suggestions.set(id, moved);
      else this.suggestions.delete(id);
    }
  }

  /**
   * Results arrived for `version`. Replaces all suggestions.
   * Returns false if the results are too old to place, so the caller rechecks.
   */
  receive(version, findings) {
    const original = this.snapshots.get(version);
    if (original === undefined || version < this.base) return false;
    for (const v of this.snapshots.keys()) if (v <= version) this.snapshots.delete(v);
    const fresh = new Map();
    for (const f of findings) {
      let s = attach(f, original);
      if (!s || this.dismissed.has(dismissKey(s))) continue;
      let text = original;
      for (let v = version; v < this.version && s; v++) {
        const change = this.history[v - this.base];
        s = carry(s, change, text);
        text = applyChange(text, change);
      }
      if (s) fresh.set(this.nextId, { ...s, id: this.nextId++ });
    }
    this.suggestions = fresh;
    return true;
  }

  list() {
    return [...this.suggestions.values()].sort((a, b) => a.start - b.start || a.end - b.end);
  }

  at(pos) {
    return this.list().filter((s) => s.start <= pos && pos <= s.end);
  }

  /**
   * Apply a suggestion's edits as one change. Returns the change, or null if
   * the text no longer matches what the suggestion expects.
   */
  apply(id) {
    const s = this.suggestions.get(id);
    if (!s || s.edits.length === 0) return null;
    if (!s.edits.every((e) => this.text.slice(e.from, e.to) === e.expect)) {
      this.suggestions.delete(id);
      return null;
    }
    const change = combine(this.text, s.edits);
    this.suggestions.delete(id);
    this.edit(change);
    return change;
  }

  dismiss(id) {
    const s = this.suggestions.get(id);
    if (!s) return;
    this.dismissed.add(dismissKey(s));
    this.suggestions.delete(id);
  }
}

/** Turn a finding from the server into a suggestion on `text`, or null if it doesn't fit. */
function attach(f, text) {
  const inside = (a, b) => Number.isInteger(a) && Number.isInteger(b) && 0 <= a && a <= b && b <= text.length;
  if (!inside(f.start, f.end)) return null;
  const edits = (f.edits ?? []).map((e) => ({ from: e.start, to: e.end, insert: e.replacement, expect: text.slice(e.start, e.end) }));
  if (!edits.every((e) => inside(e.from, e.to))) return null;
  const evidence = (f.evidence ?? []).filter((e) => inside(e.start, e.end));
  return { ...f, edits, evidence, quote: text.slice(f.start, f.end) };
}

/** Carry a suggestion through one change made to `text`, or return null if it was touched. */
function carry(s, change, text) {
  const span = mapRange(change, s.start, s.end, text);
  if (!span) return null;
  const edits = [];
  for (const e of s.edits) {
    // An insertion point has no extent, so only a change right on it can touch it.
    const r = e.from === e.to
      ? (change.from <= e.from && e.from <= change.to ? null : mapRange(change, e.from, e.to, text))
      : mapRange(change, e.from, e.to, text);
    if (!r) return null;
    edits.push({ ...e, from: r[0], to: r[1] });
  }
  const evidence = [];
  for (const e of s.evidence) {
    const r = mapRange(change, e.start, e.end, text);
    if (!r) return null; // the explanation would no longer be true
    let head = {};
    if (e.head_start != null) {
      const h = mapRange(change, e.head_start, e.head_end, text);
      if (!h) return null;
      head = { head_start: h[0], head_end: h[1] };
    }
    evidence.push({ ...e, start: r[0], end: r[1], ...head });
  }
  return { ...s, start: span[0], end: span[1], edits, evidence };
}

function dismissKey(s) {
  return `${s.rule_id}\u0000${s.quote}\u0000${s.message}`;
}
