import { readFileSync } from "node:fs";
import * as path from "node:path";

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
