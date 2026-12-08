// Checks that the specifications in this folder are complete, consistent and independent of any tool.
//
// A specification is a folder with requirements.md (or bugfix.md) and design.md, both plain Markdown. The work
// plan of a specification is not part of it: tasks are issues. Anyone must be able to read and follow a
// specification by hand, and any tool must be able to use it. So the check fails on:
//   - a missing file, or a file of another kind (for example the configuration of a tool or a task list)
//   - the name of a tool or one of its concepts, and the name of a container engine (write "container")
//   - a note about the local state of the author (local branches, "not yet pushed") and branch names
//   - a reference to a task list or to task numbers (refer to a requirement or an issue)
//   - a requirement that a "Validates" line of the design refers to but that does not exist
//
// Usage: node specs/check-specs.mjs        SPECS_ROOT overrides the folder (the tests of this script use it).
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = process.env.SPECS_ROOT ? path.resolve(process.env.SPECS_ROOT) : path.dirname(fileURLToPath(import.meta.url));

const ALLOWED_FILES = new Set(["requirements.md", "bugfix.md", "design.md"]);

const TOOL_TERMS = [
  ["kiro", /\bkiro\b/i],
  ["claude", /\bclaude\b/i],
  ["anthropic", /\banthropic\b/i],
  ["copilot", /\bcopilot\b/i],
  ["codex", /\bcodex\b/i],
  ["windsurf", /\bwindsurf\b/i],
  ["agent://", /agent:\/\//i],
  ["bundled://", /bundled:\/\//i],
  ["steering", /\bsteering\b/i],
  ["waves", /\bwaves\b/i],
  ["podman", /\bpodman\b/i],
];
const LOCAL_STATE = /\blocal branch\b|\bnot yet (?:pushed|merged)\b/i;
const BRANCH_NAME = /`((?:feat|fix|chore|refactor)\/[a-z0-9._-]+)`/g;
// "tasks.md", "task 4.2", "tasks 1 and 2", "the task list", "the first test task". A task of a user
// ("the tasks of a user") is not meant.
const TASK_REFERENCE = /\btasks\.md\b|\btasks?\s+\d|\btask list\b|\b(?:first|next|last)\s+(?:test\s+)?task\b/i;

const problems = [];

function report(message) {
  problems.push(message);
}

async function readText(file) {
  return readFile(file, "utf8");
}

/** The ids of the criteria of a requirements.md ("2.3") or of a bugfix.md ("2.1"). */
function collectRequirementIds(file, text) {
  const ids = new Set();
  if (file === "bugfix.md") {
    for (const line of text.split("\n")) {
      const match = line.match(/^(\d+\.\d+)\s/);
      if (match) ids.add(match[1]);
    }
    return ids;
  }
  let requirement = null;
  for (const line of text.split("\n")) {
    const heading = line.match(/^###\s+Requirement\s+(\d+)\b/);
    if (heading) requirement = heading[1];
    const criterion = line.match(/^(\d+)\.\s/);
    if (requirement && criterion) ids.add(`${requirement}.${criterion[1]}`);
  }
  return ids;
}

function checkTerms(label, text) {
  text.split("\n").forEach((line, index) => {
    for (const [term, pattern] of TOOL_TERMS) {
      if (pattern.test(line)) {
        report(`${label}:${index + 1}: tool-specific term "${term}". Specs must work with any tool or by hand.`);
      }
    }
    const state = line.match(LOCAL_STATE);
    if (state) report(`${label}:${index + 1}: note about a local state ("${state[0]}"). Refer to an issue or a pull request instead.`);
    if (TASK_REFERENCE.test(line)) {
      report(`${label}:${index + 1}: refers to tasks, which are not part of the specs. Refer to a requirement or an issue instead.`);
    }
    for (const branch of line.matchAll(BRANCH_NAME)) {
      report(`${label}:${index + 1}: branch name "${branch[1]}". Refer to an issue or a pull request instead.`);
    }
  });
}

function checkReferences(folder, text, requirementIds) {
  text.split("\n").forEach((line, index) => {
    const reference = line.match(/\*\*Validates:\s*Requirements\s+([^*]*)\*\*/);
    if (!reference) return;
    for (const id of reference[1].match(/\d+\.\d+/g) ?? []) {
      if (!requirementIds.has(id)) report(`${folder}/design.md:${index + 1}: requirement ${id} does not exist`);
    }
  });
}

async function checkSpec(folder) {
  const directory = path.join(root, folder);
  const entries = await readdir(directory, { withFileTypes: true });
  const names = new Set(entries.map((entry) => entry.name));
  for (const entry of entries) {
    if (entry.isDirectory() || !ALLOWED_FILES.has(entry.name)) report(`${folder}: unexpected file ${entry.name}`);
  }
  const requirementsFile = names.has("requirements.md") ? "requirements.md" : names.has("bugfix.md") ? "bugfix.md" : null;
  if (!requirementsFile) report(`${folder}: requirements.md or bugfix.md is missing`);
  if (!names.has("design.md")) report(`${folder}: design.md is missing`);
  const texts = new Map();
  for (const name of names) {
    if (ALLOWED_FILES.has(name)) texts.set(name, await readText(path.join(directory, name)));
  }
  for (const [name, text] of texts) checkTerms(`${folder}/${name}`, text);
  if (requirementsFile && texts.has("design.md")) {
    checkReferences(folder, texts.get("design.md"), collectRequirementIds(requirementsFile, texts.get(requirementsFile)));
  }
}

const folders = (await readdir(root, { withFileTypes: true }))
  .filter((entry) => entry.isDirectory() && !entry.name.startsWith(".") && entry.name !== "node_modules")
  .map((entry) => entry.name)
  .sort();
for (const folder of folders) await checkSpec(folder);

if (problems.length > 0) {
  for (const problem of problems) console.error(problem);
  console.error(`${problems.length} problem(s) found in ${folders.length} specification(s).`);
  process.exit(1);
}
console.log(`${folders.length} specification(s) checked, no problems found.`);
