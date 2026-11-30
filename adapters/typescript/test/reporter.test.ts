import { execFileSync, spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";
import { parseTestName, testName } from "../src/spec.js";

test("only a valid requirement tag qualifies as evidence", () => {
  expect(parseTestName(testName("QUEUE-001", "property", "stays bounded")))
    .toEqual({ specId: "QUEUE-001", kind: "property" });
  expect(parseTestName("[QUEUE-001|model-proof] unsupported kind")).toBeUndefined();
  expect(parseTestName("[unstructured|test] invalid ID")).toBeUndefined();
  expect(() => testName("QUEUE-001", "test", " ")).toThrow(TypeError);
});

test("actual Vitest exit and report distinguish pass, skip, setup failure, and expected failure", () => {
  const cli = fileURLToPath(new URL("../node_modules/vitest/vitest.mjs", import.meta.url));
  const result = spawnSync(process.execPath, [cli, "run", "--config", "fixtures/vitest.config.ts"],
    { encoding: "utf8", timeout: 10_000 });
  expect(result.error).toBeUndefined();
  expect(result.status, result.stderr).toBe(1);
  const report = JSON.parse(readFileSync(".vitest/spec-evidence-fixture.json", "utf8"));
  expect(report.schema_version).toBe(1);
  expect(report.checks).toHaveLength(5);
  expect(report.checks.map(({ status }: { status: string }) => status).sort())
    .toEqual(["failed", "passed", "skipped", "skipped", "unknown"]);
  expect(report.checks).toContainEqual(expect.objectContaining({
    spec_id: "QUEUE-001", kind: "test", runner: "vitest",
    name: expect.stringContaining("never enters test callback"), status: "failed",
  }));
  expect(report.checks).toContainEqual(expect.objectContaining({
    spec_id: "QUEUE-001", kind: "property", runner: "vitest", status: "passed", scenario: "bounded-queue",
  }));
}, 15_000);

test("a clean native receipt must describe the checkout containing the executed project", () => {
  const directory = mkdtempSync(join(tmpdir(), "spec-vitest-revision-"));
  const adapter = fileURLToPath(new URL("..", import.meta.url));
  const cli = join(adapter, "node_modules/vitest/vitest.mjs");
  const run = (cwd: string, ...args: string[]) => execFileSync("git", args, { cwd, encoding: "utf8" }).trim();
  try {
    const a = join(directory, "a");
    const b = join(directory, "b");
    const output = join(directory, "receipt.json");
    for (const repo of [a, b]) {
      mkdirSync(repo);
      run(repo, "init", "-q");
      writeFileSync(join(repo, ".gitignore"), "node_modules/\n");
    }
    symlinkSync(join(adapter, "node_modules"), join(b, "node_modules"), "dir");
    writeFileSync(join(b, "package.json"), JSON.stringify({ type: "module" }));
    for (const file of ["reporter.ts", "spec.ts"]) copyFileSync(join(adapter, "src", file), join(b, file));
    writeFileSync(join(b, "vitest.config.ts"),
      `import Reporter from "./reporter"; export default {test:{reporters:[new Reporter(${JSON.stringify(output)})]}};`);
    writeFileSync(join(b, "case.test.ts"),
      'import {specTest} from "./spec"; specTest("CASE-001","Case",()=>{},"one-case");\n');
    for (const repo of [a, b]) {
      run(repo, "add", ".");
      run(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture");
    }
    const verify = (cwd: string) => {
      const result = spawnSync(process.execPath, [cli, "run", "--root", b, "--config", join(b, "vitest.config.ts")],
        { cwd, encoding: "utf8", timeout: 12_000 });
      expect(result.status, result.stderr || result.stdout).toBe(0);
      const receipt = JSON.parse(readFileSync(output, "utf8"));
      expect(receipt.checks[0]).toMatchObject({ spec_id: "CASE-001", scenario: "one-case", status: "passed" });
      return receipt.source_revision;
    };
    expect(verify(a)).toBeUndefined();
    expect(verify(b)).toBe(run(b, "rev-parse", "HEAD"));
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
}, 30_000);
