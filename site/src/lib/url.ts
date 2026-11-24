const root = import.meta.env.BASE_URL;
const base = root.endsWith("/") ? root : `${root}/`;

/** A site-internal address under the configured base path. */
export function href(path = ""): string {
  return `${base}${path}`;
}
