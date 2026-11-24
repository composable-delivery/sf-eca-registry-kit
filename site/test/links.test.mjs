// Builds the site under a non-root base path, serves it there and requests every internal link and asset.
import assert from "node:assert";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as http from "node:http";
import * as os from "node:os";
import * as path from "node:path";
import { after, before, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const site = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const base = `${(process.env.SITE_BASE || "/registry-base").replace(/\/+$/, "")}/`;
const bundle = process.env.BUNDLE_DIR ?? path.join(site, "test", "fixtures", "hostile-bundle");
const out = fs.mkdtempSync(path.join(os.tmpdir(), "eca-links-"));
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };
let server;
let origin;

function serve(root) {
  return http.createServer((req, res) => {
    const url = new URL(req.url, "http://x");
    if (!url.pathname.startsWith(base)) return res.writeHead(404).end();
    let file = path.join(root, decodeURIComponent(url.pathname.slice(base.length)));
    if (!file.startsWith(root)) return res.writeHead(404).end();
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    if (!fs.existsSync(file)) return res.writeHead(404).end();
    res.writeHead(200, { "content-type": types[path.extname(file)] ?? "application/octet-stream" }).end(fs.readFileSync(file));
  });
}

function references(html) {
  return [...html.matchAll(/\s(?:href|src)="([^"]*)"/g)].map((m) => m[1].replaceAll("&amp;", "&"));
}

before(async () => {
  const result = spawnSync("npx", ["astro", "build", "--outDir", out], {
    cwd: site,
    env: { ...process.env, BUNDLE_DIR: bundle, SITE_BASE: base.slice(0, -1), SITE_URL: process.env.SITE_URL || "https://example.test" },
    encoding: "utf8",
  });
  assert.strictEqual(result.status, 0, result.stdout + result.stderr);
  server = serve(out);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
});

after(() => {
  server?.close();
  fs.rmSync(out, { recursive: true, force: true });
});

describe("every internal link and asset resolves under the base path", () => {
  it("returns 200 for all of them", async () => {
    const seen = new Set();
    const queue = [`${origin}${base}`];
    const failures = [];
    let checked = 0;
    while (queue.length > 0) {
      const page = queue.shift();
      if (seen.has(page)) continue;
      seen.add(page);
      const res = await fetch(page);
      checked += 1;
      if (res.status !== 200) {
        failures.push(`${res.status} ${page}`);
        continue;
      }
      if (!(res.headers.get("content-type") ?? "").startsWith("text/html")) continue;
      const html = await res.text();
      const ids = new Set([...html.matchAll(/\sid="([^"]*)"/g)].map((m) => m[1]));
      for (const ref of references(html)) {
        if (/^(data|mailto|javascript):/i.test(ref) || /^https?:\/\//i.test(ref) || ref.startsWith("//")) continue;
        const target = new URL(ref, page);
        if (target.hash && !target.pathname && !ref.startsWith("#")) continue;
        if (ref.startsWith("#")) {
          if (!ids.has(decodeURIComponent(ref.slice(1)))) failures.push(`missing anchor ${ref} on ${page}`);
          continue;
        }
        target.hash = "";
        queue.push(target.href);
      }
    }
    assert.deepStrictEqual(failures, []);
    assert.ok(checked >= 4, `crawled ${checked} URLs`);
    console.log(`checked ${checked} internal URLs`);
  });
});
