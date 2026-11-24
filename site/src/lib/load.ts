import { readFileSync } from "node:fs";
import * as path from "node:path";
import { parse as parseYaml } from "yaml";

/** A slug that is safe as a URL segment and a directory name. */
const SLUG = /^[a-z0-9][a-z0-9-]{0,62}$/;

export interface Publisher {
  login: string;
  displayName: string;
}

export interface IndexTemplate {
  publisher: string;
  id: string;
  version: string;
  name: string;
  summary: string;
  category: string;
  platformName: string;
  platformUrl: string;
  tags: string[];
  summaryPath: string;
}

export interface Row {
  label: string;
  text: string;
}

export interface Summary {
  source: string;
  sections: Array<{ title: string; rows: Row[] }>;
  descriptionHeading: string;
  description: Row[];
  parameters: Array<{ id: string; type: string; required: boolean; default: string }>;
  risks: Record<"scratch" | "sandbox" | "production", Array<{ id: string; severity: string; title: string; detail: string }>>;
}

export interface Registry {
  name: string;
  bundleVersion: string;
  commit: string;
  publishers: Publisher[];
  templates: IndexTemplate[];
}

type Json = Record<string, unknown>;

function object(value: unknown, where: string): Json {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`${where} is not an object`);
  }
  return value as Json;
}

function text(value: unknown, where: string): string {
  if (typeof value !== "string") throw new Error(`${where} is not a string`);
  return value;
}

function list(value: unknown, where: string): unknown[] {
  if (!Array.isArray(value)) throw new Error(`${where} is not a list`);
  return value;
}

function slug(value: unknown, where: string): string {
  const found = text(value, where);
  if (!SLUG.test(found)) throw new Error(`${where} is not a lower-case slug`);
  return found;
}

function rows(value: unknown, where: string): Row[] {
  return list(value, where).map((row, i) => {
    const r = object(row, `${where}[${i}]`);
    return { label: text(r.label, `${where}[${i}].label`), text: text(r.text, `${where}[${i}].text`) };
  });
}

function read(dir: string, file: string): unknown {
  return JSON.parse(readFileSync(path.join(dir, file), "utf8"));
}

/** Reads `index.json` of a bundle. Every path-like value is checked before it names a page. */
export function loadRegistry(dir: string): Registry {
  const index = object(read(dir, "index.json"), "index.json");
  if (index.schema !== 2) throw new Error("index.json schema is not 2");
  return {
    name: text(index.registry, "registry"),
    bundleVersion: text(index.bundleVersion, "bundleVersion"),
    commit: text(index.commit, "commit"),
    publishers: list(index.publishers, "publishers").map((p, i) => {
      const o = object(p, `publishers[${i}]`);
      return { login: slug(o.login, `publishers[${i}].login`), displayName: text(o.displayName, `publishers[${i}].displayName`) };
    }),
    templates: list(index.templates, "templates").map((t, i) => {
      const o = object(t, `templates[${i}]`);
      const platform = object(o.platform, `templates[${i}].platform`);
      return {
        publisher: slug(o.publisher, `templates[${i}].publisher`),
        id: slug(o.id, `templates[${i}].id`),
        version: text(o.version, `templates[${i}].version`),
        name: text(o.name, `templates[${i}].name`),
        summary: text(o.summary, `templates[${i}].summary`),
        category: text(o.category, `templates[${i}].category`),
        platformName: text(platform.name, `templates[${i}].platform.name`),
        platformUrl: text(platform.documentationUrl, `templates[${i}].platform.documentationUrl`),
        tags: list(o.tags, `templates[${i}].tags`).map((tag, j) => text(tag, `templates[${i}].tags[${j}]`)),
        summaryPath: text(o.summaryPath, `templates[${i}].summaryPath`),
      };
    }),
  };
}

/** Reads the worded summary of one template; the page is built from it, nothing is computed. */
export function loadSummary(dir: string, template: IndexTemplate): Summary {
  const expected = `templates/${template.publisher}/${template.id}/summary.json`;
  if (template.summaryPath !== expected) throw new Error(`${template.summaryPath} is not ${expected}`);
  const doc = object(read(dir, expected), expected);
  const risks = object(doc.risks, `${expected}.risks`);
  const kind = (name: "scratch" | "sandbox" | "production") =>
    list(risks[name], `${expected}.risks.${name}`).map((r, i) => {
      const o = object(r, `${expected}.risks.${name}[${i}]`);
      return {
        id: text(o.id, "risk.id"),
        severity: text(o.severity, "risk.severity"),
        title: text(o.title, "risk.title"),
        detail: text(o.detail, "risk.detail"),
      };
    });
  return {
    source: text(doc.source, `${expected}.source`),
    sections: list(doc.sections, `${expected}.sections`).map((s, i) => {
      const o = object(s, `${expected}.sections[${i}]`);
      return { title: text(o.title, "section.title"), rows: rows(o.rows, `${expected}.sections[${i}].rows`) };
    }),
    descriptionHeading: text(doc.descriptionHeading, `${expected}.descriptionHeading`),
    description: rows(doc.description, `${expected}.description`),
    parameters: list(doc.parameters, `${expected}.parameters`).map((p, i) => {
      const o = object(p, `${expected}.parameters[${i}]`);
      if (typeof o.required !== "boolean") throw new Error("parameter.required is not a boolean");
      return { id: text(o.id, "parameter.id"), type: text(o.type, "parameter.type"), required: o.required, default: text(o.default, "parameter.default") };
    }),
    risks: { scratch: kind("scratch"), sandbox: kind("sandbox"), production: kind("production") },
  };
}

/** The bundle directory the build renders: BUNDLE_DIR, or `bundle` beside the site. */
export function bundleDir(): string {
  return path.resolve(process.env.BUNDLE_DIR ?? "../bundle");
}

/** A documentation link is a link only when it is an https address; anything else is text. */
export function linkOf(url: string): string | undefined {
  return url.startsWith("https://") ? url : undefined;
}

/** A parameter's label and help text as the template author wrote them. */
export interface ParameterText {
  label: string;
  helpText: string;
}

/** Reads the author's label and help text per parameter id from a bundled template file. */
export function loadParameterText(dir: string, template: IndexTemplate): Map<string, ParameterText> {
  const expected = `templates/${template.publisher}/${template.id}/template.yaml`;
  const doc = object(parseYaml(readFileSync(path.join(dir, expected), "utf8")), expected);
  const found = new Map<string, ParameterText>();
  if (doc.parameters === undefined) return found;
  list(doc.parameters, `${expected}.parameters`).forEach((p, i) => {
    const o = object(p, `${expected}.parameters[${i}]`);
    found.set(text(o.id, "parameter.id"), {
      label: typeof o.label === "string" ? o.label : "",
      helpText: typeof o.helpText === "string" ? o.helpText : "",
    });
  });
  return found;
}

/** The sign-in flow named by a summary: the plugin's wording up to the first colon. */
export function flowOf(summary: Summary): string {
  const row = summary.sections.flatMap((s) => s.rows).find((r) => r.label === "Sign-in flow");
  return row ? row.text.split(":")[0] : "";
}

/** A template with everything its pages show. */
export interface Entry {
  template: IndexTemplate;
  publisher: Publisher;
  summary: Summary;
  parameterText: Map<string, ParameterText>;
  flow: string;
}

/** Reads the whole bundle once; a template whose publisher is not listed fails the build. */
export function loadEntries(dir: string): { registry: Registry; entries: Entry[] } {
  const registry = loadRegistry(dir);
  const entries = registry.templates.map((template) => {
    const publisher = registry.publishers.find((p) => p.login === template.publisher);
    if (!publisher) throw new Error(`${template.publisher} is not a listed publisher`);
    const summary = loadSummary(dir, template);
    return { template, publisher, summary, parameterText: loadParameterText(dir, template), flow: flowOf(summary) };
  });
  entries.sort((a, b) => a.template.name.localeCompare(b.template.name));
  return { registry, entries };
}

/** `owner/repo` of a registry named `@owner/repo`; undefined for any other shape. */
export function repositoryOf(registry: Registry): string | undefined {
  const m = /^@([a-z0-9][a-z0-9-]*)\/([A-Za-z0-9][A-Za-z0-9._-]*)$/.exec(registry.name);
  return m ? `${m[1]}/${m[2]}` : undefined;
}

/** GitHub links for a registry; each is undefined unless the bundle's name and commit are well formed. */
export function githubLinks(registry: Registry, entry?: Entry) {
  const repo = repositoryOf(registry);
  if (!repo) return {};
  const root = `https://github.com/${repo}`;
  const pinned = /^[0-9a-f]{40}$/.test(registry.commit);
  return {
    repo: root,
    discussions: `${root}/discussions`,
    newIssue: `${root}/issues/new/choose`,
    source: entry && pinned ? `${root}/tree/${registry.commit}/templates/${entry.template.publisher}/${entry.template.id}` : undefined,
  };
}

/** A filter value as used in attributes and select options; angle brackets are dropped so it cannot read as markup. */
export function filterKey(value: string): string {
  return value.replace(/[<>]/g, "");
}
