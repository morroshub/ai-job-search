#!/usr/bin/env bun

import { existsSync, readdirSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = new Set(process.argv.slice(2));
const allowed = new Set([
  "--check",
  "--json",
  "--help",
  "--link-hermes",
  "--no-hermes-link",
]);
const unknown = [...args].find((arg) => !allowed.has(arg));

if (unknown) {
  console.error(`Unknown option: ${unknown}`);
  process.exit(2);
}

if (args.has("--link-hermes") && args.has("--no-hermes-link")) {
  console.error("--link-hermes and --no-hermes-link cannot be used together.");
  process.exit(2);
}

if (args.has("--help")) {
  console.log(`Usage: bun tools/bootstrap.ts [--check] [--json] [--link-hermes | --no-hermes-link]\n\n` +
    `Without --check, installs dependencies for every portal CLI and links the local skill into Hermes when available.\n` +
    `--check reports prerequisites and planned work without writing files.\n` +
    `--link-hermes links the skill without reinstalling portal dependencies.\n` +
    `--no-hermes-link installs portal dependencies without changing Hermes config.\n` +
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
const hermesSkillsRoot = skillsRoot.replaceAll("\\", "/");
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

const configuredHermes = process.env.HERMES_CLI;
const hermesCommand = configuredHermes && existsSync(configuredHermes)
  ? configuredHermes
  : commandPath("hermes");

const prerequisites = {
  bun: { available: commandPath("bun") !== null, command: "bun" },
  git: { available: commandPath("git") !== null, command: "git" },
  python: {
    available: commandPath("python3", "python", "py") !== null,
    command: basename(commandPath("python3", "python", "py") ?? ""),
  },
  hermes: {
    available: hermesCommand !== null,
    command: basename(hermesCommand ?? ""),
  },
  claude: { available: commandPath("claude") !== null, command: "claude" },
};

const checkOnly = args.has("--check");
const linkOnly = args.has("--link-hermes");
const noHermesLink = args.has("--no-hermes-link");

const basePayload = {
  tool: "ai-job-search",
  mode: checkOnly ? "check" : linkOnly ? "link-hermes" : "install",
  repo: repoRoot,
  writes_candidate_data: false,
  hermes_skill_dir: hermesSkillsRoot,
  prerequisites,
  portal_clis: portalClis,
};

if (checkOnly) {
  if (args.has("--json")) {
    console.log(JSON.stringify({
      ...basePayload,
      hermes_link: {
        status: prerequisites.hermes.available ? "available" : "unavailable",
        writes_hermes_config: false,
      },
    }));
  } else {
    console.log(`AI Job Search bootstrap check`);
    console.log(`Portal CLIs: ${portalClis.length}`);
    for (const [name, state] of Object.entries(prerequisites)) {
      console.log(`- ${name}: ${state.available ? "available" : "missing"}`);
    }
    console.log(`No candidate data or Hermes config was written.`);
  }
  process.exit(0);
}

if (!linkOnly) {
  for (const portal of portalClis) {
    if (!args.has("--json")) console.log(`Installing ${portal.id} dependencies...`);
    const result = Bun.spawnSync(["bun", "install", "--frozen-lockfile"], {
      cwd: join(repoRoot, portal.path),
      stdout: args.has("--json") ? "pipe" : "inherit",
      stderr: args.has("--json") ? "pipe" : "inherit",
    });
    if (result.exitCode !== 0) {
      console.error(`Failed to install ${portal.id} dependencies.`);
      process.exit(result.exitCode || 1);
    }
  }
}

type HermesLink = {
  status: "linked" | "already-linked" | "skipped" | "unavailable";
  writes_hermes_config: boolean;
};

function outputText(value: Uint8Array | undefined): string {
  return value ? new TextDecoder().decode(value).trim() : "";
}

function linkHermesSkills(): HermesLink {
  if (!hermesCommand) {
    return { status: "unavailable", writes_hermes_config: false };
  }

  const getResult = Bun.spawnSync(
    [hermesCommand, "config", "get", "skills.external_dirs"],
    { stdout: "pipe", stderr: "pipe" },
  );
  const getStdout = outputText(getResult.stdout);
  const getStderr = outputText(getResult.stderr);
  let externalDirs: unknown = [];
  if (getResult.exitCode === 0) {
    try {
      externalDirs = JSON.parse(getStdout || "[]");
    } catch {
      console.error("Hermes returned invalid JSON for skills.external_dirs.");
      process.exit(1);
    }
  } else if (!`${getStdout}\n${getStderr}`.toLowerCase().includes("not set")) {
    console.error(`Could not read Hermes skills.external_dirs: ${getStderr || getStdout}`);
    process.exit(getResult.exitCode || 1);
  }

  if (!Array.isArray(externalDirs) || !externalDirs.every((item) => typeof item === "string")) {
    console.error("Hermes skills.external_dirs must be a list of paths.");
    process.exit(1);
  }

  const samePath = (left: string, right: string) => {
    const normalize = (value: string) => value.replaceAll("\\", "/").replace(/\/$/, "");
    const normalizedLeft = normalize(left);
    const normalizedRight = normalize(right);
    return process.platform === "win32"
      ? normalizedLeft.toLowerCase() === normalizedRight.toLowerCase()
      : normalizedLeft === normalizedRight;
  };
  if (externalDirs.some((item) => samePath(item, hermesSkillsRoot))) {
    return { status: "already-linked", writes_hermes_config: false };
  }

  const updatedDirs = [...externalDirs, hermesSkillsRoot];
  const setResult = Bun.spawnSync(
    [hermesCommand, "config", "set", "skills.external_dirs", JSON.stringify(updatedDirs)],
    { stdout: "pipe", stderr: "pipe" },
  );
  if (setResult.exitCode !== 0) {
    console.error(`Could not update Hermes skills.external_dirs: ${outputText(setResult.stderr)}`);
    process.exit(setResult.exitCode || 1);
  }
  return { status: "linked", writes_hermes_config: true };
}

let hermesLink: HermesLink;
if (noHermesLink) {
  hermesLink = { status: "skipped", writes_hermes_config: false };
} else {
  hermesLink = linkHermesSkills();
  if (linkOnly && hermesLink.status === "unavailable") {
    console.error("Hermes Agent is not installed; cannot link the local job-search skill.");
    process.exit(1);
  }
}

const resultPayload = {
  ...basePayload,
  installed: linkOnly ? [] : portalClis.map((item) => item.id),
  hermes_link: hermesLink,
};

if (args.has("--json")) {
  console.log(JSON.stringify(resultPayload));
} else {
  console.log("\nBootstrap complete. No candidate data was written.");
  if (hermesLink.status === "linked") {
    console.log(`Hermes now scans: ${hermesSkillsRoot}`);
  } else if (hermesLink.status === "already-linked") {
    console.log("Hermes already scans this repository's skills.");
  } else if (hermesLink.status === "unavailable") {
    console.log("Hermes was not found. Install it, then run: bun tools/bootstrap.ts --link-hermes");
  }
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
