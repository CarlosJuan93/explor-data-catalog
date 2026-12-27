#!/usr/bin/env node
// One-command setup for the EXPLOR catalog app.
//
//   npm run setup                       interactive
//   npm run setup -- --workspace-id <guid> --lakehouse-id <guid> [--deploy]
//   npm run setup -- --dry-run          print what would happen
//
// It installs dependencies, creates rayfin/rayfin.yml from the example, registers the Lakehouse
// SQL analytics connector, and optionally deploys. Run the pipeline pl_explor_refresh once before
// deploying so the catalog tables exist.

import { spawnSync } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import readline from "node:readline/promises";
import { fileURLToPath } from "node:url";

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const rayfinDir = path.join(projectRoot, "rayfin");
const configPath = path.join(rayfinDir, "rayfin.yml");
const examplePath = path.join(rayfinDir, "rayfin.example.yml");
const connectorDir = path.join(rayfinDir, "connectors", "catalog");
const guid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const args = process.argv.slice(2);
const flag = (name) => args.includes(`--${name}`);
const option = (name) => {
  const index = args.indexOf(`--${name}`);
  return index >= 0 ? args[index + 1] : undefined;
};
const dryRun = flag("dry-run");

function step(message) {
  console.log(`\n▶ ${message}`);
}

function run(command, commandArgs, cwd = projectRoot) {
  console.log(`  $ ${command} ${commandArgs.join(" ")}`);
  if (dryRun) return;
  const result = spawnSync(command, commandArgs, { cwd, stdio: "inherit", shell: process.platform === "win32" });
  if (result.status !== 0) {
    console.error(`\nCommand failed: ${command} ${commandArgs.join(" ")}`);
    process.exit(result.status ?? 1);
  }
}

function checkNode() {
  const major = Number(process.versions.node.split(".")[0]);
  // Supported range of the Rayfin CLI 2.x.
  if (![20, 22, 24].includes(major)) {
    console.error(`Node.js ${process.versions.node} is not supported by the Rayfin CLI. Use Node 20, 22 or 24.`);
    process.exit(1);
  }
  console.log(`Node.js ${process.versions.node} is supported.`);
}

async function ask(question, current) {
  if (current) return current;
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  const answer = (await rl.question(question)).trim();
  rl.close();
  return answer;
}

async function guidValue(label, hint, current) {
  const value = await ask(`${label}\n  (${hint})\n  > `, current);
  if (!guid.test(value)) {
    console.error(`"${value}" is not a valid GUID.`);
    process.exit(1);
  }
  return value;
}

step("Checking prerequisites");
checkNode();

if (!flag("skip-install")) {
  step("Installing dependencies");
  run("npm", ["install"]);
  run("npm", ["install"], path.join(projectRoot, "frontend"));
}

step("Preparing rayfin/rayfin.yml");
if (existsSync(configPath)) {
  console.log("  rayfin/rayfin.yml already exists - keeping it.");
} else {
  console.log("  Creating rayfin/rayfin.yml from rayfin.example.yml");
  if (!dryRun) copyFileSync(examplePath, configPath);
}

const configText = existsSync(configPath) ? readFileSync(configPath, "utf8") : "";
if (/^\s*-\s*name:\s*catalog\s*$/m.test(configText)) {
  step("Connector 'catalog' is already registered - skipping");
} else {
  step("Registering the Lakehouse SQL analytics connector");
  const workspaceId = await guidValue(
    "Fabric workspace ID",
    "the GUID after /groups/ in the workspace URL",
    option("workspace-id"),
  );
  const lakehouseId = await guidValue(
    "Lakehouse ID",
    "the GUID after /lakehouses/ in the Lakehouse URL",
    option("lakehouse-id"),
  );

  // `connector add` writes placeholder entity files; keep the ones shipped with the app.
  const backup = mkdtempSync(path.join(tmpdir(), "explor-connector-"));
  const entityFiles = existsSync(connectorDir) ? readdirSync(connectorDir).filter((f) => f.endsWith(".ts")) : [];
  if (!dryRun) for (const file of entityFiles) cpSync(path.join(connectorDir, file), path.join(backup, file));
  try {
    run("npx", [
      "rayfin", "connector", "add",
      "--type", "fabric-sqlanalytics",
      "--workspace-id", workspaceId,
      "--item-id", lakehouseId,
      "--name", "catalog",
      "--operations", "read",
      "-y",
    ]);
  } finally {
    if (!dryRun) {
      for (const file of entityFiles) cpSync(path.join(backup, file), path.join(connectorDir, file));
      rmSync(backup, { recursive: true, force: true });
    }
  }
}

if (flag("deploy")) {
  step("Deploying");
  run("npx", ["rayfin", "up"]);
} else {
  console.log("\n✔ Setup complete. Run the pipeline pl_explor_refresh once, then deploy with: npx rayfin up");
}
