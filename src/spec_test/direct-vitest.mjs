// Run only the exact top-level helper calls emitted by the v1 TypeScript scanner.
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [file, output] = process.argv.slice(2);
const requests = JSON.parse(readFileSync(0, "utf8"));
const require = createRequire(resolve("package.json"));
const { createVitest } = await import(pathToFileURL(require.resolve("vitest/node")).href);
const escape = text => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const checks = requests.map(({ id, symbol }) => {
  const cut = symbol.indexOf(": ");
  const kind = symbol.slice(0, cut) === "specTest" ? "test" : "property";
  const title = escape(symbol.slice(cut + 2));
  return { symbol, pattern: new RegExp(`^\\[${id}\\|${kind}(?:\\|[a-z][a-z0-9-]*)?\\] ${title}$`, "u") };
});
const ctx = await createVitest("test", {
  root: process.cwd(), watch: false, update: false, reporters: ["dot"],
  testNamePattern: checks.map(check => check.pattern.source).join("|"),
});
try {
  await ctx.standalone();
  const specs = (await ctx.globTestSpecifications([file])).filter(spec => spec.moduleId === file);
  if (specs.length !== 1) throw new Error(`Expected one Vitest module for ${file}, found ${specs.length}`);
  const run = await ctx.runTestSpecifications(specs);
  const results = [];
  for (const {symbol, pattern} of checks) {
    const matches = run.testModules.flatMap(mod => [...mod.children.allTests()])
      .filter(test => pattern.test(test.fullName));
    if (matches.length !== 1) {
      results.push([symbol, "unknown"]);
      continue;
    }
    const [test] = matches;
    const state = test.result().state;
    results.push([test.fullName, test.options.fails && state === "passed" ? "unknown" : state]);
  }
  if (run.unhandledErrors.length || run.testModules.some(mod => mod.errors().length)) {
    results.push(["Vitest session", "failed"]);
  }
  writeFileSync(output, JSON.stringify(results));
} finally {
  await ctx.close();
}
