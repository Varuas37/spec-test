import { spawnSync } from "node:child_process";
import { mkdirSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, relative, resolve, sep } from "node:path";
import type { Reporter, TestSpecification } from "vitest/node";
import { parseTestName, type TestKind } from "./spec.js";

type Status = "passed" | "failed" | "skipped" | "unknown";
type Check = {
  spec_id: string;
  kind: TestKind;
  runner: "vitest";
  name: string;
  status: Status;
  scenario?: string;
};

type ModuleSource = Pick<TestSpecification, "moduleId" | "project">;

function cleanRevision(modules: readonly ModuleSource[]): string | undefined {
  if (!modules.length) return undefined;
  const git = (...args: string[]): string | undefined => {
    const result = spawnSync("git", ["--literal-pathspecs", ...args], { encoding: "utf8" });
    return result.status === 0 ? result.stdout.trim() : undefined;
  };
  const top = git("rev-parse", "--show-toplevel");
  if (!top || git("status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none") !== "") return undefined;

  // A reporter can run in checkout A while Vitest loads its project, config
  // and tests from checkout B. Only a single tracked project can be pinned.
  const files = new Set<string>();
  for (const { moduleId, project } of modules) {
    const config = project.vite.config;
    const inputs = [
      moduleId, project.config.root, project.globalConfig.root,
      ...config.configFileDependencies, ...(config.configFile ? [config.configFile] : []),
    ];
    for (const path of inputs) {
      if (!isAbsolute(path)) return undefined;
      let actual: string;
      try { actual = realpathSync(path); } catch { return undefined; }
      const rel = relative(top, actual);
      if (rel === ".." || rel.startsWith(".." + sep) || isAbsolute(rel)) return undefined;
      if (rel) files.add(actual);
    }
  }
  if (git("ls-files", "--error-unmatch", "--", ...files) === undefined) return undefined;
  return git("rev-parse", "--verify", "HEAD");
}

export default class SpecReporter implements Reporter {
  private readonly output: string;
  private readonly tmp: string;
  private revision?: string;

  constructor(path = ".vitest/spec-evidence.json") {
    this.output = resolve(path);
    this.tmp = `${this.output}.${process.pid}.tmp`;
  }

  onTestRunStart(specifications: ReadonlyArray<TestSpecification>): void {
    // A failed or killed run must not leave a previous run's success evidence.
    rmSync(this.output, { force: true });
    this.revision = cleanRevision(specifications);
  }

  onTestRunEnd(...[modules, errors, reason]: Parameters<NonNullable<Reporter["onTestRunEnd"]>>): void {
    const checks: Check[] = [];
    const unreliable = errors.length > 0 || reason === "interrupted";
    for (const module of modules) {
      const file = relative(process.cwd(), module.moduleId).replaceAll("\\", "/");
      for (const test of module.children.allTests()) {
        const tag = parseTestName(test.name);
        if (!tag) continue;
        const state = test.result().state;
        const status: Status = state === "failed" || state === "skipped" ? state
          : state === "passed" && !unreliable && !test.options.fails ? "passed" : "unknown";
        checks.push({
          spec_id: tag.specId,
          kind: tag.kind,
          scenario: tag.scenario,
          runner: "vitest",
          name: `${file}::${test.fullName}`,
          status,
        });
      }
    }
    // Workers may complete in any order; keep evidence stable.
    checks.sort((a, b) => a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
    const source_revision = this.revision === cleanRevision(modules) ? this.revision : undefined;
    mkdirSync(dirname(this.output), { recursive: true });
    try {
      writeFileSync(this.tmp, JSON.stringify({ schema_version: 1, checks, source_revision }, null, 2) + "\n", {
        flag: "wx",
      });
      renameSync(this.tmp, this.output);
    } finally {
      rmSync(this.tmp, { force: true });
    }
  }
}
