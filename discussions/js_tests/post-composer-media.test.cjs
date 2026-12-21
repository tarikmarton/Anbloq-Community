const { test } = require("node:test");
const assert = require("node:assert/strict");
const { mediaKind, insertion, emotesFromSet, searchEmotes, gifsFromResponse } = require("../static/discussions/js/post-composer-media.js");
const emote = "https://cdn.7tv.app/emote/01FGH8NE3800064MEQW00DNBNG/2x.webp";
const gif = "https://media2.giphy.com/media/v1.Y2lkPTQ/good123/giphy.gif?cid=abc&ep=v1&ct=g";

test("only HTTPS raster assets from the two exact providers can be embedded", () => {
  assert.equal(mediaKind(emote), "emote");
  assert.equal(mediaKind(gif), "gif");
  assert.equal(mediaKind("https://cdn.7tv.app/emote/60ae7316f7c927fad14e6ca2/1x.webp"), "emote");
  for (const url of ["https://evil.test/x.gif", "https://media.giphy.com.evil.test/x.gif", "javascript:alert(1)",
    "data:image/svg+xml,bad", "http://media.giphy.com/media/id/giphy.gif", "https://user@media.giphy.com/media/id/giphy.gif",
    "https://media.giphy.com:443/media/id/giphy.gif", "https://media.giphy.com/media/../bad.gif", "https://cdn.7tv.app/emote/id/2x.svg",
    "https://media.giphy.com/media/id/giphy.gif#bad", "https://media.giphy.com/media/id/giphy.gif?a=(bad)"]) {
    assert.equal(mediaKind(url), null, url);
  }
});

test("insertion preserves surrounding text and all provider query parameters", () => {
  const result = insertion("before after", 7, 7, { kind: "emote", url: emote, name: "PETPET" });
  assert.equal(result.value, `before ![PETPET](${emote}) after`);
  assert.equal(result.start, result.end);
  const block = insertion("beforeafter", 6, 6, { kind: "gif", url: gif, name: "A [reaction]\nGIF" });
  assert.equal(block.value, `before\n\n![A  reaction  GIF](${gif})\n\nafter`);
  assert.equal(insertion("text", 0, 0, { kind: "gif", url: emote }), null);
});

test("7TV global/set payloads support current ULID and legacy ids and reject hostile assets", () => {
  const payload = { emotes: [
    { name: "Alias", data: { name: "Original", host: { url: "//cdn.7tv.app/emote/01FGH8NE3800064MEQW00DNBNG", files: [{ name: "1x.webp" }, { name: "2x.webp" }] } } },
    { name: "bad", data: { host: { url: "https://evil.test/track", files: [{ name: "2x.webp" }] } } },
    { name: "missing" },
  ] };
  assert.deepEqual(emotesFromSet(payload), [{ kind: "emote", name: "Alias", url: emote, preview: emote }]);
  assert.deepEqual(emotesFromSet({}), []);
});

test("7TV catalog search sends the query and page without credentials and validates result assets", async t => {
  const signal = new AbortController().signal;
  const query = 'KEKW " &';
  const payload = { data: { emotes: { search: { pageCount: 3, items: [
    { defaultName: "KEKW", images: [{ url: emote.replace("/2x.", "/1x.") }, { url: emote }] },
    { defaultName: "Invalid asset", images: [{ url: emote.replace("cdn.7tv.app", "evil.test") }] },
    { defaultName: "Pending", images: [] },
  ] } } } };
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify(payload)));

  assert.deepEqual(await searchEmotes(query, 2, 24, signal), {
    items: [{ kind: "emote", name: "KEKW", url: emote, preview: emote }],
    hasMore: true,
  });
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "https://7tv.io/v4/gql");
  assert.equal(options.method, "POST");
  assert.equal(options.credentials, "omit");
  assert.equal(options.signal, signal);
  assert.deepEqual(JSON.parse(options.body).variables, { query, page: 2, perPage: 24 });
  assert.equal((await searchEmotes(query, 3, 24, signal)).hasMore, false);
});

test("7TV GraphQL errors are surfaced instead of being treated as empty results", async t => {
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify({ errors: [{ message: "Rate limited" }] })));
  await assert.rejects(searchEmotes("KEKW", 1, 24), /7TV emote search/);
});

test("GIPHY preserves result order and URLs and selects lighter preview renditions", () => {
  const payload = { data: [
    { title: "first", images: { downsized_medium: { url: gif }, fixed_width_small: { url: gif, webp: gif.replace(".gif?", ".webp?") } } },
    { title: "second", images: { original: { url: gif } } },
    { title: "invalid", images: { original: { url: "https://evil.test/track.gif" } } },
  ] };
  const result = gifsFromResponse(payload);
  assert.deepEqual(result.map(item => item.name), ["first", "second"]);
  assert.equal(result[0].url, gif);
  assert.equal(result[0].preview, gif.replace(".gif?", ".webp?"));
  assert.equal(result[1].preview, gif);
});
