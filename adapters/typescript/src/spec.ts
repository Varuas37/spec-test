import { test } from "vitest";

export type TestKind = "test" | "property";

const SCENARIO = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/u;
const ID = /^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+$/;

export function testName(specId: string, kind: TestKind, title: string, scenario?: string): string {
  if (!ID.test(specId) || !title.trim() || /[\r\n]/.test(title)) {
    throw new TypeError("Specify a requirement ID and a nonempty single-line test title");
  }
  if (scenario !== undefined && !SCENARIO.test(scenario)) throw new TypeError("Invalid scenario name");
  return `[${specId}|${kind}${scenario ? "|" + scenario : ""}] ${title}`;
}

export function parseTestName(name: string): { specId: string; kind: TestKind; scenario?: string } | undefined {
  const match = /^\[([^|\]]+)\|(test|property)(?:\|([a-z][a-z0-9]*(?:-[a-z0-9]+)*))?\] .+$/u.exec(name);
  if (!match || !ID.test(match[1])) return undefined;
  return { specId: match[1], kind: match[2] === "test" ? "test" : "property", ...(match[3] ? { scenario: match[3] } : {}) };
}

export function specTest(specId: string, title: string, run: () => void | Promise<void>, scenario?: string): void {
  test(testName(specId, "test", title, scenario), run);
}

export function specProperty(specId: string, title: string, run: () => void | Promise<void>, scenario?: string): void {
  test(testName(specId, "property", title, scenario), run);
}
