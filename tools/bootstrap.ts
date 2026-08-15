#!/usr/bin/env bun

import { existsSync, readdirSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = new Set(process.argv.slice(2));
const allowed = new Set(["--check", "--json", "--help"]);
const unknown = [...args].find((arg) => !allowed.has(arg));

if (unknown) {
  console.error(`Unknown option: ${unknown}`);
  process.exit(2);
}

if (args.has("--help")) {
  console.log(`Usage: bun tools/bootstrap.ts [--check] [--json]\n\n` +
    `Without --check, installs dependencies for every portal CLI.\n` +
    `--check reports prerequisites and planned work without writing files.\n` +
    `--json emits machine-readable output.`);
  process.exit(0);
}

function commandPath(...names: string[]): string | null {
  for (const name of names) {
    const found = Bun.which(name);
    if (found) return found;
  }
  return null;
}

const skillsRoot = join(repoRoot, ".agents", "skills");
const portalClis = readdirSync(skillsRoot, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .map((entry) => {
    const relativePath = join(".agents", "skills", entry.name, "cli");
    const packageJson = join(repoRoot, relativePath, "package.json");
    return {
      id: entry.name,
      path: relativePath.replaceAll("\\", "/"),
      package_json: existsSync(packageJson),
    };
  })
  .filter((item) => item.package_json)
  .sort((left, right) => left.id.localeCompare(right.id));

const prerequisites = {
  bun: { available: commandPath("bun") !== null, command: "bun" },
  git: { available: commandPath("git") !== null, command: "git" },
  python: {
    available: commandPath("python3", "python", "py") !== null,
    command: basename(commandPath("python3", "python", "py") ?? ""),
  },
  hermes: { available: commandPath("hermes") !== null, command: "hermes" },
  claude: { available: commandPath("claude") !== null, command: "claude" },
};

const checkOnly = args.has("--check");
const payload = {
  tool: "ai-job-search",
  mode: checkOnly ? "check" : "install",
  repo: repoRoot,
  writes_profile: false,
  prerequisites,
  portal_clis: portalClis,
};

if (checkOnly) {
  if (args.has("--json")) {
    console.log(JSON.stringify(payload));
  } else {
    console.log(`AI Job Search bootstrap check`);
    console.log(`Portal CLIs: ${portalClis.length}`);
    for (const [name, state] of Object.entries(prerequisites)) {
      console.log(`- ${name}: ${state.available ? "available" : "missing"}`);
    }
    console.log(`No profile or candidate data was written.`);
  }
  process.exit(0);
}

if (!prerequisites.python.available) {
  console.error("Python 3.10+ is required. Install Python, then run this command again.");
  process.exit(1);
}

for (const portal of portalClis) {
  if (!args.has("--json")) console.log(`Installing ${portal.id} dependencies...`);
  const result = Bun.spawnSync(["bun", "install"], {
    cwd: join(repoRoot, portal.path),
    stdout: args.has("--json") ? "pipe" : "inherit",
    stderr: args.has("--json") ? "pipe" : "inherit",
  });
  if (result.exitCode !== 0) {
    console.error(`Failed to install ${portal.id} dependencies.`);
    process.exit(result.exitCode || 1);
  }
}

if (args.has("--json")) {
  console.log(JSON.stringify({ ...payload, installed: portalClis.map((item) => item.id) }));
} else {
  console.log("\nBootstrap complete. No profile or candidate data was written.");
  console.log(`Next: cd "${repoRoot}"`);
  if (prerequisites.hermes.available) {
    console.log("Start Hermes Agent and run: /job-search setup");
  } else if (prerequisites.claude.available) {
    console.log("Start Claude Code and run: /setup");
  } else {
    console.log("Install Hermes Agent or Claude Code, then run the repository setup workflow.");
    console.log("Hermes: https://hermes-agent.nousresearch.com/docs/");
  }
}
