// Serialize only the formatting understood by Django's post_format renderer.
const wrappers = { bold: "**", italic: "*", strike: "~~", code: "`" };

function renderSpans(spans) {
  let result = "";
  for (let start = 0; start < spans.length;) {
    const mark = spans[start].marks[0];
    let end = start + 1;
    if (!mark) {
      result += spans[start].text;
    } else {
      while (spans[end]?.marks[0]?.eq(mark)) end++;
      const text = renderSpans(spans.slice(start, end).map(span => ({
        text: span.text, marks: span.marks.slice(1),
      })));
      if (mark.type.name === "link") {
        const href = mark.attrs.href;
        const label = text.replace(/[\[\]]/g, char => char === "[" ? "(" : ")");
        // Keep bare URLs bare so they don't become entries in the source list.
        result += !label || href === text || href === `https://${text}`
          ? text : `[${label.slice(0, 500)}](${href.replace(/\(/g, "%28").replace(/\)/g, "%29")})${label.slice(500)}`;
      } else {
        const marker = wrappers[mark.type.name];
        result += marker ? marker + text + marker : text;
      }
    }
    start = end;
  }
  return result;
}

function inline(node) {
  const lines = [[]];
  node.forEach(child => {
    if (child.type.name === "hardBreak") {
      lines.push([]);
    } else if (child.type.name === "postMedia") {
      const { alt, url } = child.attrs;
      lines.at(-1).push({ text: `![${alt.replace(/[\[\]\r\n]/g, " ").slice(0, 300)}](${url})`, marks: [] });
    } else if (child.isText) {
      const order = ["link", "strike", "bold", "italic", "code"];
      const marks = child.marks.filter(mark => order.includes(mark.type.name))
        .sort((a, b) => order.indexOf(a.type.name) - order.indexOf(b.type.name));
      lines.at(-1).push({ text: child.text, marks });
    }
  });
  return lines.map(renderSpans).join("\n");
}

function blocks(node, render = block) {
  const parts = [];
  node.forEach(child => parts.push(render(child)));
  return parts;
}

function textLines(node) {
  if (node.type.name === "codeBlock") return node.textContent.split("\n");
  if (node.isTextblock) return inline(node).split("\n");
  return blocks(node, textLines).flat();
}

function block(node) {
  switch (node.type.name) {
    case "heading":
      return "#".repeat(node.attrs.level - 1) + " " + inline(node).replace(/\n/g, " ");
    case "horizontalRule": return "---";
    case "codeBlock": {
      const language = /^[A-Za-z0-9_+-]{1,30}$/.test(node.attrs.language || "") ? node.attrs.language : "";
      return "```" + language + "\n" + node.textContent + "\n```";
    }
    case "blockquote":
      return blocks(node, child => textLines(child).join("\n")).join("\n\n")
        .split("\n").map(line => "> " + line).join("\n");
    case "orderedList":
    case "bulletList":
      return blocks(node, item => blocks(item, child => child.isTextblock
        ? textLines(child).join(" ") : textLines(child)).flat()).flat().filter(line => line.trim())
        .map((line, index) => (node.type.name === "orderedList" ? `${index + 1}. ` : "- ") + line).join("\n");
    default: return inline(node);
  }
}

export function postMarkup(doc) {
  return blocks(doc).filter(part => part.trim()).join("\n\n").trim();
}
