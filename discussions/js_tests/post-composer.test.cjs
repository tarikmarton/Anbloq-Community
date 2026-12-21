const { test } = require("node:test");
const assert = require("node:assert/strict");
const { format, continueList, History, clearPendingUploads } = require("../static/discussions/js/post-composer-commands.js");

test("reload recovery drops unavailable upload references while keeping text and code", () => {
  const code = '`![](upload:new-2)`\n\n```md\n![](upload:new-3)\n```';
  assert.equal(clearPendingUploads(`Before ![Photo](upload:new-1) after.\n\n${code}`), `Before Photo after.\n\n${code}`);
  const saved = '![Photo](/media/posts/1/images/display/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.webp)';
  assert.equal(clearPendingUploads(saved), saved);
});

test("source titles replace the selected text while retaining its position", () => {
  const result = format("Before selected after", 7, 15, "link", { url: "https://example.org/report", text: "Report" });
  assert.equal(result.value, "Before [Report](https://example.org/report) after");
  assert.equal(result.value.slice(result.start, result.end), "Report");
});

test("inline tools wrap and toggle the selected text without losing its selection", () => {
  for (const [action, marker] of Object.entries({ bold: "**", italic: "*", strike: "~~", code: "`" })) {
    const result = format("hello world", 6, 11, action);
    assert.equal(result.value, `hello ${marker}world${marker}`);
    assert.equal(result.value.slice(result.start, result.end), "world");
    const toggled = format(result.value, result.start, result.end, action);
    assert.deepEqual(toggled, { value: "hello world", start: 6, end: 11 });
  }
});

test("block tools operate on complete lines and toggle their own prefix", () => {
  const result = format("before\none\ntwo\nafter", 8, 14, "ordered");
  assert.equal(result.value, "before\n1. one\n2. two\nafter");
  assert.equal(format(result.value, result.start, result.end, "ordered").value, "before\none\ntwo\nafter");
  assert.equal(format("- one\n- two", 0, 11, "quote").value, "> one\n> two");
  assert.equal(format("one\ntwo", 0, 4, "heading").value, "# one\ntwo");
  assert.equal(format("\nsecond", 0, 0, "heading").value, "# Text\nsecond");
});

test("inline formatting across paragraphs wraps each line and preserves blank lines", () => {
  const result = format("first\n\nsecond", 0, 13, "bold");
  assert.equal(result.value, "**first**\n\n**second**");
  assert.equal(format(result.value, result.start, result.end, "bold").value, "first\n\nsecond");
});

test("collapsed block edits preserve the cursor inside the current line", () => {
  assert.deepEqual(format("hello", 3, 3, "subheading"), { value: "## hello", start: 6, end: 6 });
  assert.deepEqual(format("## hello", 6, 6, "subheading"), { value: "hello", start: 3, end: 3 });
});

test("empty edits select a localized placeholder", () => {
  const result = format("", 0, 0, "bold", { placeholder: "Wort" });
  assert.deepEqual(result, { value: "**Wort**", start: 2, end: 6 });
});

test("links preserve URL parentheses as encoded characters", () => {
  const result = format("Read source", 5, 11, "link", { url: "https://example.com/a_(b)?q=one&x=two" });
  assert.equal(result.value, "Read [source](https://example.com/a_%28b%29?q=one&x=two)");
  assert.equal(result.value.slice(result.start, result.end), "source");
});

test("code blocks wrap complete lines and can be removed again", () => {
  const result = format("before\na < b\nafter", 8, 9, "codeblock");
  assert.equal(result.value, "before\n```\na < b\n```\nafter");
  assert.equal(format(result.value, result.start, result.end, "codeblock").value, "before\na < b\nafter");
  assert.equal(format("", 0, 0, "codeblock", { placeholder: "Code" }).value, "```\nCode\n```");
});

test("rules are separated from adjacent paragraphs", () => {
  const result = format("beforeafter", 6, 6, "rule");
  assert.equal(result.value, "before\n\n---\n\nafter");
  assert.equal(result.start, 13);
});

test("Enter continues and exits lists and quotes", () => {
  for (const [text, expected] of [["- one", "- one\n- "], ["9. nine", "9. nine\n10. "], ["> quote", "> quote\n> "]]) {
    assert.equal(continueList(text, text.length, text.length).value, expected);
  }
  assert.deepEqual(continueList("one\n- ", 6, 6), { value: "one\n", start: 4, end: 4 });
  assert.equal(continueList("```\n- code", 10, 10), null);
  assert.equal(continueList("- one", 2, 2), null);
  assert.equal(continueList("- one", 0, 5), null);
});

const state = value => ({ value, start: value.length, end: value.length });
test("history coalesces typing, keeps formatting separate and restores selections", () => {
  const history = new History(state(""));
  history.record(state("h"), "typing", 1000);
  history.record(state("hi"), "typing", 1100);
  history.rememberSelection({ value: "hi", start: 0, end: 2 });
  history.record({ value: "**hi**", start: 2, end: 4 });
  assert.deepEqual(history.undo(), { value: "hi", start: 0, end: 2 });
  assert.equal(history.undo().value, "");
  assert.equal(history.redo().value, "hi");
  assert.equal(history.redo().value, "**hi**");
});

test("history discards redo after a new edit and bounds retained states", () => {
  const history = new History(state(""), 3);
  for (const text of ["a", "ab", "abc"]) history.record(state(text));
  assert.equal(history.states.length, 3);
  assert.equal(history.undo().value, "ab");
  history.record(state("abcd"));
  assert.equal(history.canRedo, false);
  assert.equal(history.redo(), null);
  assert.equal(history.undo().value, "ab");
  assert.equal(history.undo().value, "a");
  assert.equal(history.undo(), null);
});

test("moving the cursor breaks the typing group", () => {
  const history = new History(state("a"));
  history.record(state("ab"), "typing", 1000);
  history.rememberSelection({ value: "ab", start: 0, end: 0 });
  history.record({ value: "cab", start: 1, end: 1 }, "typing", 1100);
  assert.equal(history.undo().value, "ab");
});
