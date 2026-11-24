import { defineConfig } from "astro/config";

// SITE_BASE and SITE_URL come from the Pages configuration; empty means a root site.
export default defineConfig({
  output: "static",
  base: process.env.SITE_BASE || "/",
  site: process.env.SITE_URL || undefined,
  build: { format: "directory", inlineStylesheets: "always" },
  devToolbar: { enabled: false },
});
