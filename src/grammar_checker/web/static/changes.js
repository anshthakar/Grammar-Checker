// A change replaces text.slice(from, to) with `insert`. Offsets are UTF-16
// code units, as in the browser; the server converts to and from code points.

/** Apply a change to a string. */
export function applyChange(text, change) {
  return text.slice(0, change.from) + change.insert + text.slice(change.to);
}

/**
 * Work out the single change that turned `before` into `after`.
 *
 * Several changes can explain the same result: typing "a" in "a|a" could have
 * inserted either "a". The caret position after the edit decides, so the
 * change is where the person actually typed.
 */
export function diff(before, after, caret = after.length) {
  if (before === after) return null;
  // Nothing after the caret was typed, so the shared suffix may not reach past it.
  const maxSuffix = Math.min(before.length, after.length - Math.min(caret, after.length));
  let suffix = 0;
  while (suffix < maxSuffix && before[before.length - 1 - suffix] === after[after.length - 1 - suffix]) suffix++;
  const maxPrefix = Math.min(before.length, after.length) - suffix;
  let prefix = 0;
  while (prefix < maxPrefix && before[prefix] === after[prefix]) prefix++;
  // Never split a surrogate pair (emoji and other astral characters).
  if (prefix > 0 && isHighSurrogate(before.charCodeAt(prefix - 1))) prefix--;
  if (suffix > 0 && isLowSurrogate(before.charCodeAt(before.length - suffix))) suffix--;
  return { from: prefix, to: before.length - suffix, insert: after.slice(prefix, after.length - suffix) };
}

const isHighSurrogate = (c) => c >= 0xd800 && c <= 0xdbff;
const isLowSurrogate = (c) => c >= 0xdc00 && c <= 0xdfff;

/**
 * Where does `pos` end up after `change`?
 * `assoc` decides for a position exactly where text was inserted:
 * -1 stays before the new text, 1 moves after it.
 */
export function mapPos(change, pos, assoc = -1) {
  const delta = change.insert.length - (change.to - change.from);
  if (pos < change.from || (pos === change.from && assoc < 0)) return pos;
  if (pos > change.to || (pos === change.to && change.to > change.from)) return pos + delta;
  return assoc < 0 ? change.from : change.from + change.insert.length;
}

const WORD = /[\p{L}\p{N}'’_]/u;

/**
 * Map a range [start, end) through a change.
 * Returns null if the change touched the range: replaced any of it, inserted
 * inside it, or typed onto either end of a word ("are" + "s" = "ares").
 */
export function mapRange(change, start, end, text) {
  const { from, to, insert } = change;
  if (from < end && to > start) return null; // overlaps
  if (from === to) {
    if (from > start && from < end) return null; // inserted inside
    const glued =
      (from === end && end > start && WORD.test(text[end - 1] ?? "") && WORD.test(insert[0] ?? "")) ||
      (from === start && end > start && WORD.test(text[start] ?? "") && WORD.test(insert.at(-1) ?? ""));
    if (glued) return null;
  } else if (to === start || from === end) {
    // A deletion or replacement right next to the range can join a word onto it.
    const left = from === end ? text[end - 1] : null;
    const right = to === start ? text[start] : null;
    if ((left && WORD.test(left) && WORD.test(insert[0] ?? text[to] ?? "")) ||
        (right && WORD.test(right) && WORD.test(insert.at(-1) ?? text[from - 1] ?? ""))) return null;
  }
  return [mapPos(change, start, 1), mapPos(change, end, -1)];
}

/**
 * Combine several non-overlapping edits on the same text into one change,
 * so they apply (and undo) as a single step. Throws if any two overlap.
 */
export function combine(text, edits) {
  if (edits.length === 0) return null;
  const sorted = [...edits].sort((a, b) => a.from - b.from || a.to - b.to);
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i].from < sorted[i - 1].to) throw new Error("Edits overlap");
  }
  const from = sorted[0].from;
  const to = Math.max(...sorted.map((e) => e.to));
  let insert = "";
  let at = from;
  for (const e of sorted) {
    insert += text.slice(at, e.from) + e.insert;
    at = e.to;
  }
  insert += text.slice(at, to);
  return { from, to, insert };
}
