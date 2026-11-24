// Builds the site against hostile bundles and checks that nothing a bundle says becomes markup.
import assert from "node:assert";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const site = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const temp = [];

function build(bundle) {
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "eca-site-"));
  temp.push(out);
  const result = spawnSync("npx", ["astro", "build", "--outDir", out], {
    cwd: site,
    env: { ...process.env, BUNDLE_DIR: path.join(site, "test", "fixtures", bundle) },
    encoding: "utf8",
  });
  return { out, result };
}

function pages(dir) {
  const found = [];
  const walk = (current) => {
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) walk(full);
      else found.push(full);
    }
  };
  walk(dir);
  return found;
}

after(() => {
  for (const dir of temp) fs.rmSync(dir, { recursive: true, force: true });
});

describe("the site renders a hostile bundle as text", () => {
  const { out, result } = build("hostile-bundle");
  const files = result.status === 0 ? pages(out) : [];
  const html = files.filter((f) => f.endsWith(".html")).map((f) => fs.readFileSync(f, "utf8"));

  it("builds", () => {
    assert.strictEqual(result.status, 0, result.stdout + result.stderr);
    assert.ok(html.length >= 2, "an index page and a template page");
  });

  it("ships no script and no markup the bundle supplied", () => {
    const all = html.join("\n");
    assert.ok(!all.includes("<script>"), "no inline script");
    for (const tag of ["<img", "<svg", "<iframe", "<b>", "<u>", "<a href=\"javascript", "<a href='javascript"]) {
      assert.ok(!all.toLowerCase().includes(tag.toLowerCase()), `output contains ${tag}`);
    }
    const markup = all.replace(/="[^"]*"/g, '=""').replace(/>[^<]*</g, "><");
    assert.ok(!/\son\w+=/i.test(markup), "an event handler attribute");
    assert.ok(all.includes("&lt;script&gt;alert("), "the hostile name is shown as text");
    assert.ok(all.includes("&lt;img src=x onerror=alert("), "the hostile summary is shown as text");
  });

  it("shows a link only when it is an https address", () => {
    const all = html.join("\n");
    assert.ok(!/href="javascript:/i.test(all));
    assert.ok(all.includes("documentation: javascript:alert(&#39;url&#39;)") || all.includes("documentation: javascript:alert('url')"), "an unsafe link is text");
  });

  it("renders markdown and entities in a bundle's text as they are", () => {
    const all = html.join("\n");
    assert.ok(all.includes("[click](javascript:alert(3)) **bold**"), "no markdown rendering");
    assert.ok(all.includes("&amp;amp;"), "an entity in the text is escaped again, not decoded");
    assert.ok(!all.includes("<strong>bold"));
  });

  it("loads no external resource and ships one same-site script", () => {
    const js = files.filter((f) => f.endsWith(".js")).map((f) => path.basename(f));
    assert.deepStrictEqual(js, ["site.js"]);
    const all = html.join("\n");
    const external = [...all.matchAll(/<(?:link|script)[^>]+(?:src|href)="([^"]*)"/gi)].map((m) => m[1]).filter((u) => !u.startsWith("/") && u !== "data:,");
    assert.deepStrictEqual(external, []);
  });
});

describe("the site refuses a bundle whose names could leave the output directory", () => {
  it("fails the build", () => {
    const { result } = build("bad-path-bundle");
    assert.notStrictEqual(result.status, 0);
    assert.match(result.stdout + result.stderr, /not a lower-case slug/);
  });
});
