import { defineConfig } from "astro/config";

// Static output only: no server code and no client script is shipped.
export default defineConfig({
  output: "static",
  base: process.env.SITE_BASE ?? "/",
  site: process.env.SITE_URL,
  build: { format: "directory" },
  devToolbar: { enabled: false },
});
