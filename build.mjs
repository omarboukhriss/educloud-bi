import * as esbuild from "esbuild";
import { cpSync, mkdirSync, rmSync } from "node:fs";

const watch = process.argv.includes("--watch");
rmSync("dist", { recursive: true, force: true });
mkdirSync("dist", { recursive: true });
cpSync("public", "dist", { recursive: true });
const opts = {
  entryPoints: ["src/main.jsx"], bundle: true, minify: !watch, sourcemap: watch,
  outfile: "dist/app.js", loader: { ".js": "jsx" }, jsx: "automatic", target: "es2020",
  define: { "process.env.NODE_ENV": watch ? '"development"' : '"production"' },
};
if (watch) { const ctx = await esbuild.context(opts); await ctx.watch(); }
else await esbuild.build(opts);
