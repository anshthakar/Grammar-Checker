# The editor: applying suggestions without breaking the text

`grammar-check --serve` opens a local editor. You type and the checker marks the text as you go.
Put the cursor in a marked word to see the rule and the grammatical relations behind the mark,
then apply the fix or dismiss it.

Applying a fix sounds like string replacement. It isn't, for three reasons:

1. **The text moves while the check runs.** A check is sent at version 12 of the text. The reply
   comes back 150 ms later, while the person is at version 15. Offsets from the reply now point at
   the wrong characters.
2. **The checker reads prose, but the person edits Markdown.** In `The **list** of items are`,
   the parser has to see `The list of items are`. A fix computed on the prose has to land in the
   source without deleting a `**`.
3. **An edit has to behave like typing.** The cursor has to stay where it was, and Ctrl+Z has to
   undo the fix in one step.

Each problem is handled in its own layer, and each layer has its own tests.

| Layer | File | Tests |
|---|---|---|
| Changes: diffing, position mapping, combining edits | `web/static/changes.js` | `tests/js/session.test.mjs` |
| Session: versions, carrying suggestions forward, applying | `web/static/session.js` | `tests/js/session.test.mjs` |
| Markup: prose ↔ source offsets, edits that keep formatting | `markup.py` | `tests/test_markup.py` |
| Server: UTF-16 offsets, refusing other sites | `web/__init__.py` | `tests/test_web.py` |

## 1. Every edit is a change, and positions are mapped through it

A *change* is `{from, to, insert}`: replace `text[from:to]` with `insert`. The browser doesn't report
what was typed, so after each input event the editor diffs the old text against the new. Two
details matter here:

- **The caret decides between equal diffs.** Typing `a` into `a|a` gives `aaa`, and that could be
  an insertion at 0, 1 or 2. The diff may not take a shared suffix past the caret, because nothing
  after the caret was typed. Without this rule, suggestions next to the typing would sometimes
  be shifted or dropped.
- **Surrogate pairs are never split.** An emoji is two UTF-16 units, and a diff that ends between
  them would make a change that can't be shown. The diff moves its boundary out of the pair.

`mapPos(change, pos, assoc)` says where a position goes after a change. `assoc` settles the one
position that is ambiguous, the point where the text was inserted: should it stay before the new
text or move after it? Cursors use 1 (after). A suggestion's start uses 1 and its end uses −1, so
a range never grows to take in text typed right next to it.

`mapRange` refuses to map a range that the change *touched*, and returns null. A change touches
a range when it:

- overlaps the range,
- inserts inside it, or
- joins a word onto either end of it. Typing `s` after `are` gives `ares`. The range `are` still
  maps cleanly, but the suggestion is about a word that no longer exists. Deleting the space
  between `are` and `on` joins words in the same way.

## 2. A suggestion is dropped, never misplaced

The session keeps every change since the oldest check still in flight (up to 1,000). When results
for version *v* arrive, each finding is first attached to the text of version *v*. It records the
text its edits expect to replace. Then it is carried through each change made since. A finding
is dropped, not moved, if any change touched:

- its marked span,
- any span its edits replace,
- any word its explanation points at, including the heads of relations. If `list` was retyped as
  `lists`, the note "list is the subject (nsubj) of are" is no longer true. It must not be shown
  next to a correct-looking edit.

Dropping errs on the safe side. The next check, 350 ms after typing stops, brings back anything
that still applies. Results older than the stored history are refused, and the editor checks
again.

Before a fix is applied, the session compares the text each edit expects with what is there now.
If they differ, it refuses and says so. With the carrying rules this shouldn't happen, so the check
is a backstop.

**Several edits apply as one change.** A finding can carry several edits. MOD004, for example,
deletes `only ` before the verb and inserts `only ` before its object. `combine()` sorts them,
refuses overlaps, and builds one change covering all of them. One change means one undo step
and one mapping for the cursor.

**Dismissals** are keyed on rule, quoted text and message, not on position. A dismissed
suggestion stays dismissed when text above it changes, and comes back if the words change.

## 3. Applying a fix behaves like typing

The editor is a plain `<textarea>`. The fix goes through `document.execCommand("insertText")`
on a selection of exactly the changed range. That is the one way to change a textarea that joins
the browser's own undo history, so Ctrl+Z undoes the fix like any other typing. If the browser
refuses, the editor falls back to `setRangeText`, which still edits in place but may not be
undoable. Then it checks that the textarea and the session agree.

The cursor is saved before the fix and mapped through the change afterwards. If you are typing
in the next sentence, your cursor stays in the same place in that sentence, not at the fix.

The textarea's text is transparent. A "mirror" element behind it, laid out with identical metrics,
draws the visible text, the marks and the dimmed Markdown syntax. The SVG arcs over a marked word
draw the dependency relations from its explanation. The textarea keeps the browser's own caret, selection,
input methods and accessibility. That is why it is a textarea and not a `contenteditable` that
would have to rebuild all of them.

## 4. Formatting survives the fix

`markup.project(source)` hides inline Markdown from the parser: emphasis markers, code backticks,
link and image syntax (the URL and title), and backslash escapes. It keeps, for every prose
character, the index of the source character it came from. Each paragraph, heading and list item
is parsed on its own (`split_blocks`), so a heading never runs into the next sentence.

Findings come back in prose offsets and are mapped to the source. Edits are harder.
`source_edits()` handles them:

- **No hidden characters inside the replaced span → unchanged.** `are` → `is` is a plain
  replacement at the mapped position. This is the common case, and nothing is trimmed: a fix
  replaces exactly what the rule said it would.
- **Hidden characters inside the span** → keep whole words that match at the start and end. The
  middle is then split into runs of visible source characters. The new text goes into the first
  run, and the others are deleted. Markers stay put, so `We left *in order* to go` becomes
  `We left to go`: the emptied `*…*` pair is removed with its contents, and no stray `**` is left
  behind. `in *order to*` → `to` keeps the emphasis: `*to*`.
- **Edits that end up touching are merged into one, and overlapping edits raise an error.** A broken
  edit is a bug to fix, not something to apply anyway.

`tests/test_markup.py` checks each of these, and checks that a finding's evidence points at
source characters.

This is a deliberate subset of Markdown: enough to edit prose written in Markdown. Fenced code
blocks, tables and HTML aren't recognised, so the checker reads their contents as prose.

## 5. Speed: only changed paragraphs are parsed

Each block's findings are cached by its text, in block-relative offsets (`BlockCache`, 4,096
entries). A re-check parses only the paragraphs that changed and shifts the cached findings for
the rest. The phrasing model uses the same cache.

Measured on 40 Brown paragraphs (1,302 words) with `en_core_web_sm`:

| | Time |
|---|---|
| First check of the whole document | 1.3 s |
| Re-check after editing one paragraph | 60 ms median, 77 ms max |

The editor waits until typing has paused for 350 ms, then sends a check. It sends one at a
time; if the text changed during a check, it checks again when the reply arrives.

## 6. The server

The server is Python's `ThreadingHTTPServer` with one endpoint, `POST /api/check`, and the static
page. It has no dependencies beyond the checker.

- **It binds to 127.0.0.1**, so the text never leaves the computer. Requests aren't logged.
  On Windows the server claims its port exclusively. Otherwise a second copy could bind the same
  port without an error, and requests would go to either one.
- **It refuses other web pages.** A page on another site can send a POST to localhost without
  asking. The server refuses requests whose `Origin` isn't the editor's own address, and requests
  whose `Host` isn't `127.0.0.1` or `localhost`. The Host check stops DNS rebinding.
- **It converts offsets to UTF-16.** Python counts code points and JavaScript counts UTF-16
  units, so after an emoji they differ. The server converts every offset (span, evidence, heads,
  edits) before sending it.
- **The phrasing model loads on first use.** If its packages are missing, the reply says how to
  install them, and grammar checking carries on.

## Limits

- **The parser limits what the rules can see.** *The dogs in the yard barks loudly.* is flagged
  for agreement. Add *, walking down the street* and spaCy's small model reads "the yard barks"
  as a noun phrase, the object of "in". The sentence is then reported as a fragment, and the
  agreement error is missed. The editor can only mark what the rules find (see
  [design.md](design.md)).
- **One editor per server.** Checks run one at a time, because a spaCy pipeline isn't
  thread-safe. That is fine for one person on their own computer.
- **The browser's undo history is plain text.** Undoing a fix restores the text, and the next
  check restores the marks. Marks aren't kept with the undo history.
- **Markdown support is partial.** See section 4.
