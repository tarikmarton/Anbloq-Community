((root, factory) => {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.AnbloqPostComposer = api;
})(globalThis, () => {
  "use strict";

  function replace(value, from, to, insertion, start, end = start) {
    return { value: value.slice(0, from) + insertion + value.slice(to), start, end };
  }

  function lineRange(value, start, end) {
    const last = end > start && value[end - 1] === "\n" ? end - 1 : end;
    const from = value.lastIndexOf("\n", Math.max(0, start - 1)) + 1;
    const next = value.indexOf("\n", last);
    return { from: start === 0 ? 0 : from, to: next < 0 ? value.length : next };
  }

  function format(value, start, end, action, options = {}) {
    const selected = value.slice(start, end);
    const placeholder = options.placeholder || "Text";
    const markers = { bold: "**", italic: "*", strike: "~~", code: "`" };
    const marker = markers[action];
    if (marker) {
      if (selected.includes("\n")) {
        const lines = selected.split("\n");
        const remove = lines.filter(line => line.trim()).every(line => line.startsWith(marker) && line.endsWith(marker) && line.length > marker.length * 2);
        const formatted = lines.map(line => !line.trim() ? line : remove
          ? line.slice(marker.length, -marker.length) : marker + line + marker).join("\n");
        return replace(value, start, end, formatted, start, start + formatted.length);
      }
      if (value.slice(start - marker.length, start) === marker && value.slice(end, end + marker.length) === marker) {
        return replace(value, start - marker.length, end + marker.length, selected, start - marker.length, end - marker.length);
      }
      if (selected.startsWith(marker) && selected.endsWith(marker) && selected.length > marker.length * 2) {
        const inner = selected.slice(marker.length, -marker.length);
        return replace(value, start, end, inner, start, start + inner.length);
      }
      const content = selected || placeholder;
      return replace(value, start, end, marker + content + marker, start + marker.length, start + marker.length + content.length);
    }
    if (action === "link") {
      const content = options.text || selected || options.placeholder || "Link text";
      const url = (options.url || "https://").replace(/\(/g, "%28").replace(/\)/g, "%29");
      return replace(value, start, end, `[${content}](${url})`, start + 1, start + 1 + content.length);
    }
    if (action === "rule") return replace(value, end, end, "\n\n---\n\n", end + 7);

    const { from, to } = lineRange(value, start, end);
    const block = value.slice(from, to);
    if (action === "codeblock") {
      if (value.slice(from - 4, from) === "```\n" && value.slice(to, to + 4) === "\n```") {
        return replace(value, from - 4, to + 4, block, from - 4, from - 4 + block.length);
      }
      const content = block || options.placeholder || "Code";
      const cursor = from + 4 + start - from;
      return replace(value, from, to, `\`\`\`\n${content}\n\`\`\``,
        !block || start !== end ? from + 4 : cursor,
        !block || start !== end ? from + 4 + content.length : cursor);
    }

    const prefixes = { heading: "# ", subheading: "## ", smallheading: "### ", quote: "> ", list: "- ", ordered: "1. " };
    const prefix = prefixes[action];
    if (!prefix) return { value, start, end };
    const target = action === "ordered" ? /^\d+[.)]\s+/ : new RegExp("^" + prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const lines = (block || placeholder).split("\n");
    const remove = lines.filter(line => line.trim()).every(line => target.test(line));
    let item = 0;
    const formatted = lines.map(line => {
      if (!line.trim()) return line;
      if (remove) return line.replace(target, "");
      const plain = line.replace(/^(?:#{1,3}\s+|>\s?|[-*]\s+|\d+[.)]\s+)/, "");
      return (action === "ordered" ? `${++item}. ` : prefix) + plain;
    }).join("\n");
    if (!block) return replace(value, from, to, formatted, from + prefix.length, from + formatted.length);
    if (start === end) {
      const delta = formatted.length - block.length;
      const cursor = Math.max(from, start + delta);
      return replace(value, from, to, formatted, cursor);
    }
    return replace(value, from, to, formatted, from, from + formatted.length);
  }

  function continueList(value, start, end) {
    if (start !== end || (start < value.length && value[start] !== "\n")) return null;
    if (value.slice(0, start).split("\n").filter(line => /^\s*```/.test(line)).length % 2) return null;
    const from = value.lastIndexOf("\n", start - 1) + 1;
    const line = value.slice(from, start);
    const match = /^(\s*)(?:(\d{1,9})[.)]|([-*])|(>))\s+(.*)$/.exec(line);
    if (!match) return null;
    if (!match[5].trim()) return replace(value, from, start, "", from);
    const prefix = match[1] + (match[2] ? `${Number(match[2]) + 1}. ` : `${match[3] || match[4]} `);
    return replace(value, start, end, "\n" + prefix, start + prefix.length + 1);
  }

  class History {
    constructor(initial, limit = 80) {
      this.states = [{ ...initial }];
      this.index = 0;
      this.limit = limit;
      this.lastGroup = "";
      this.lastTime = 0;
    }
    get canUndo() { return this.index > 0; }
    get canRedo() { return this.index < this.states.length - 1; }
    rememberSelection(state) {
      const previous = this.states[this.index];
      if (previous.value === state.value) {
        if (previous.start !== state.start || previous.end !== state.end) this.lastGroup = "";
        this.states[this.index] = { ...state };
      }
    }
    record(state, group = "", time = Date.now()) {
      if (this.states[this.index].value === state.value) { this.rememberSelection(state); return; }
      this.states.splice(this.index + 1);
      if (group && group === this.lastGroup && time - this.lastTime < 750 && this.index > 0) {
        this.states[this.index] = { ...state };
      } else {
        this.states.push({ ...state });
        if (this.states.length > this.limit) this.states.shift();
        this.index = this.states.length - 1;
      }
      this.lastGroup = group;
      this.lastTime = time;
    }
    undo() {
      this.lastGroup = "";
      return this.canUndo ? { ...this.states[--this.index] } : null;
    }
    redo() {
      this.lastGroup = "";
      return this.canRedo ? { ...this.states[++this.index] } : null;
    }
  }

  function clearPendingUploads(value) {
    // Browsers clear file inputs after a failed submission or a reload. Keep
    // ordinary text and code examples, but never bind a new file to stale keys.
    let inCode = false;
    return value.split('\n').map(line => {
      const stripped = line.trim();
      if (inCode) {
        if (stripped === '```') inCode = false;
        return line;
      }
      if (/^```[A-Za-z0-9_+-]{0,30}$/.test(stripped)) { inCode = true; return line; }
      return line.replace(/`[^`\n]+`|!\[([^\[\]\n]{0,300})\]\(upload:new-[1-9][0-9]{0,12}\)/g,
        (match, label) => label === undefined ? match : label);
    }).join('\n');
  }

  return { format, continueList, History, clearPendingUploads };
});
