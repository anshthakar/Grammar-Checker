// Run: node --test tests/js
import assert from "node:assert/strict";
import { test } from "node:test";

import { applyChange, combine, diff, mapPos, mapRange } from "../../src/grammar_checker/web/static/changes.js";
import { Session } from "../../src/grammar_checker/web/static/session.js";

// --- diff --------------------------------------------------------------------

test("diff finds where the person typed, using the caret", () => {
  assert.deepEqual(diff("aa", "aaa", 1), { from: 0, to: 0, insert: "a" });
  assert.deepEqual(diff("aa", "aaa", 2), { from: 1, to: 1, insert: "a" });
  assert.deepEqual(diff("aa", "aaa", 3), { from: 2, to: 2, insert: "a" });
  assert.deepEqual(diff("the the", "the", 3), { from: 3, to: 7, insert: "" });
  assert.deepEqual(diff("the the", "the", 0), { from: 0, to: 4, insert: "" });
  assert.equal(diff("same", "same", 2), null);
});

test("diff handles replacement, paste over a selection, and emoji", () => {
  // The smallest change: "was" -> "were" keeps the "w".
  assert.deepEqual(diff("They was late", "They were late", 9), { from: 6, to: 8, insert: "ere" });
  assert.deepEqual(diff("a 🌳 b", "a 🌲 b", 4), { from: 2, to: 4, insert: "🌲" });
  for (const [a, b, caret] of [["", "x", 1], ["x", "", 0], ["abc", "xyz", 3], ["aaaa", "aa", 1], ["🌳🌳", "🌳", 2]]) {
    assert.equal(applyChange(a, diff(a, b, caret)), b);
  }
});

test("diff round-trips random edits", () => {
  let seed = 7;
  const rand = (n) => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) % n);
  const alphabet = "ab 🌳.";
  const pick = (n) => Array.from({ length: n }, () => [...alphabet][rand(5)]).join("");
  for (let i = 0; i < 2000; i++) {
    const before = pick(rand(8));
    const from = rand(before.length + 1);
    const to = from + rand(before.length - from + 1);
    const insert = pick(rand(4));
    const after = before.slice(0, from) + insert + before.slice(to);
    const caret = from + insert.length;
    const change = diff(before, after, caret);
    if (change) assert.equal(applyChange(before, change), after, JSON.stringify({ before, after, caret }));
  }
});

// --- mapping -----------------------------------------------------------------

test("positions move with insertions and deletions", () => {
  const ins = { from: 4, to: 4, insert: "xx" };
  assert.equal(mapPos(ins, 3), 3);
  assert.equal(mapPos(ins, 4, -1), 4);
  assert.equal(mapPos(ins, 4, 1), 6);
  assert.equal(mapPos(ins, 5), 7);
  const del = { from: 2, to: 5, insert: "" };
  assert.equal(mapPos(del, 1), 1);
  assert.equal(mapPos(del, 3), 2);
  assert.equal(mapPos(del, 5), 2);
  assert.equal(mapPos(del, 9), 6);
});

test("a range survives edits elsewhere and is dropped when touched", () => {
  const text = "They was late today.";
  const was = [5, 8];
  assert.deepEqual(mapRange({ from: 0, to: 0, insert: "So " }, ...was, text), [8, 11]);
  assert.deepEqual(mapRange({ from: 14, to: 19, insert: "now" }, ...was, text), [5, 8]);
  assert.deepEqual(mapRange({ from: 4, to: 4, insert: " all" }, ...was, text), [9, 12]); // "They all was"
  assert.equal(mapRange({ from: 6, to: 7, insert: "e" }, ...was, text), null); // inside
  assert.equal(mapRange({ from: 8, to: 8, insert: "n't" }, ...was, text), null); // glued on: "wasn't"
  assert.equal(mapRange({ from: 5, to: 5, insert: "s" }, ...was, text), null); // glued on: "swas"
  assert.equal(mapRange({ from: 4, to: 5, insert: "" }, ...was, text), null); // joins words: "Theywas"
  assert.deepEqual(mapRange({ from: 8, to: 8, insert: "," }, ...was, text), [5, 8]); // punctuation is fine
});

test("combine makes one change from several edits, and refuses overlaps", () => {
  const text = "He only ate three apples.";
  const edits = [{ from: 3, to: 8, insert: "" }, { from: 12, to: 12, insert: "only " }];
  const change = combine(text, edits);
  assert.equal(applyChange(text, change), "He ate only three apples.");
  assert.throws(() => combine(text, [{ from: 0, to: 5, insert: "" }, { from: 3, to: 4, insert: "x" }]));
});

// --- Session -----------------------------------------------------------------

const finding = (start, end, replacement, extra = {}) => ({
  rule_id: "SVA001", severity: "error", start, end, message: "m",
  evidence: [{ kind: "arc", text: "x", start, end, relation: "nsubj", note: "" }],
  edits: replacement === null ? [] : [{ start, end, replacement }],
  ...extra,
});

test("results for an old version land on the right words after typing", () => {
  const s = new Session("They was late.");
  const { version } = s.checking();
  s.edit({ from: 0, to: 0, insert: "Yesterday " }); // typed while the check ran
  assert.ok(s.receive(version, [finding(5, 8, "were")]));
  const [sug] = s.list();
  assert.equal(s.text.slice(sug.start, sug.end), "was");
  const change = s.apply(sug.id);
  assert.equal(s.text, "Yesterday They were late.");
  assert.deepEqual(change, { from: 15, to: 18, insert: "were" });
});

test("a suggestion whose words were edited meanwhile is dropped, not misplaced", () => {
  const s = new Session("They was late.");
  const { version } = s.checking();
  s.edit({ from: 5, to: 8, insert: "were" }); // fixed it by hand
  s.receive(version, [finding(5, 8, "were")]);
  assert.equal(s.list().length, 0);
});

test("a suggestion is dropped when a word its explanation points at changes", () => {
  const s = new Session("The list are long.");
  const { version } = s.checking();
  s.receive(version, [{
    ...finding(9, 12, "is"),
    evidence: [{ kind: "arc", text: "list", start: 4, end: 8, relation: "nsubj", note: "", head: "are", head_start: 9, head_end: 12 }],
  }]);
  assert.equal(s.list().length, 1);
  s.edit({ from: 8, to: 8, insert: "s" }); // "lists are" is now correct
  assert.equal(s.list().length, 0);
});

test("applying one suggestion removes the ones it overlaps and moves the rest", () => {
  const s = new Session("There are several reason for it, and they was late.");
  const { version } = s.checking();
  s.receive(version, [
    finding(6, 9, "is", { rule_id: "SVA003" }),
    finding(10, 24, null, { rule_id: "AWK001", severity: "suggestion" }), // "several reason"
    finding(42, 45, "were"),
  ]);
  const [are, , was] = s.list();
  s.apply(are.id);
  assert.equal(s.text, "There is several reason for it, and they was late.");
  const left = s.list();
  assert.deepEqual(left.map((x) => s.text.slice(x.start, x.end)), ["several reason", "was"]);
  s.apply(left[1].id);
  assert.equal(s.text, "There is several reason for it, and they were late.");
});

test("two edits in one suggestion apply as one change", () => {
  const s = new Session("He only ate three apples.");
  const { version } = s.checking();
  s.receive(version, [{ ...finding(3, 7, null, { rule_id: "MOD004" }), edits: [
    { start: 3, end: 8, replacement: "" }, { start: 12, end: 12, replacement: "only " },
  ] }]);
  s.edit({ from: 25, to: 25, insert: " Really." });
  const change = s.apply(s.list()[0].id);
  assert.equal(s.text, "He ate only three apples. Really.");
  assert.equal(s.history.at(-1), change);
});

test("an insertion point is dropped if text is typed exactly there", () => {
  const s = new Session("He only ate three apples.");
  const { version } = s.checking();
  s.receive(version, [{ ...finding(3, 7, null), edits: [
    { start: 3, end: 8, replacement: "" }, { start: 12, end: 12, replacement: "only " },
  ] }]);
  s.edit({ from: 12, to: 12, insert: "the " });
  assert.equal(s.list().length, 0);
});

test("apply refuses when the text no longer matches", () => {
  const s = new Session("They was late.");
  const { version } = s.checking();
  s.receive(version, [finding(5, 8, "were")]);
  const [sug] = s.list();
  s.text = "They wa! late."; // a change the session wasn't told about
  assert.equal(s.apply(sug.id), null);
  assert.equal(s.text, "They wa! late.");
});

test("results older than an earlier result are rejected", () => {
  const s = new Session("They was late.");
  const first = s.checking();
  s.edit({ from: 14, to: 14, insert: " Very." });
  const second = s.checking();
  assert.ok(s.receive(second.version, [finding(5, 8, "were")]));
  assert.equal(s.receive(first.version, []), false); // arrived late: ignored
  assert.equal(s.list().length, 1);
});

test("dismissed suggestions stay dismissed after the next check", () => {
  const s = new Session("Mistakes were made.");
  let v = s.checking().version;
  s.receive(v, [finding(9, 18, null, { rule_id: "PAS002" })]);
  s.dismiss(s.list()[0].id);
  s.edit({ from: 19, to: 19, insert: " Oops." });
  v = s.checking().version;
  s.receive(v, [finding(9, 18, null, { rule_id: "PAS002" })]);
  assert.equal(s.list().length, 0);
});

test("findings with offsets outside the text are ignored", () => {
  const s = new Session("Short.");
  const v = s.checking().version;
  s.receive(v, [finding(4, 40, "x"), finding(-1, 2, "x"), finding(0, 5, "Long")]);
  assert.equal(s.list().length, 1);
});

test("random typing never leaves a suggestion on the wrong words", () => {
  let seed = 11;
  const rand = (n) => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) % n);
  for (let round = 0; round < 300; round++) {
    const s = new Session("They was late and the dogs barks loudly at night.");
    const v = s.checking().version;
    for (let i = 0; i < rand(6); i++) {
      const from = rand(s.text.length + 1);
      const to = Math.min(s.text.length, from + rand(4));
      s.edit({ from, to, insert: ["", "x", " ", "ab "][rand(4)] });
    }
    s.receive(v, [finding(5, 8, "were"), finding(27, 32, "bark")]);
    for (const sug of s.list()) {
      assert.equal(s.text.slice(sug.start, sug.end), sug.quote);
      for (const e of sug.edits) assert.equal(s.text.slice(e.from, e.to), e.expect);
    }
  }
});
