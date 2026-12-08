import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./check-specs.mjs", import.meta.url));

const REQUIREMENTS = `# Requirements Document

### Requirement 1: Example

#### Acceptance Criteria

1. THE Backend SHALL do the first thing.
2. THE Backend SHALL do the second thing.
`;

const DESIGN = `# Design Document

The design.

## Correctness Properties

**Property 1: Example**

**Validates: Requirements 1.1, 1.2**
`;

/** A valid specification folder, with some files replaced or added. `null` removes a file. */
function spec(overrides = {}) {
  const files = { "requirements.md": REQUIREMENTS, "design.md": DESIGN };
  for (const [name, content] of Object.entries(overrides)) {
    if (content === null) delete files[name];
    else files[name] = content;
  }
  return files;
}

/** Runs the check on a temporary specs folder. `folders` maps a folder name to its files. */
async function runCheck(folders) {
  const root = await mkdtemp(path.join(os.tmpdir(), "specs-check-"));
  try {
    await writeFile(path.join(root, "README.md"), "# Specs\n");
    for (const [folder, files] of Object.entries(folders)) {
      for (const [name, content] of Object.entries(files)) {
        const target = path.join(root, folder, name);
        await mkdir(path.dirname(target), { recursive: true });
        await writeFile(target, content);
      }
    }
    const result = spawnSync(process.execPath, [script], {
      env: { ...process.env, SPECS_ROOT: root },
      encoding: "utf8",
    });
    return { status: result.status, output: `${result.stdout}${result.stderr}` };
  } finally {
    await rm(root, { recursive: true, force: true });
  }
}

test("a complete specification passes", async () => {
  const result = await runCheck({ "example-spec": spec() });
  assert.equal(result.status, 0, result.output);
});

test("a missing file is reported", async () => {
  const result = await runCheck({ "example-spec": spec({ "design.md": null }) });
  assert.equal(result.status, 1);
  assert.match(result.output, /example-spec: design\.md is missing/);
});

test("a bug fix specification may use bugfix.md instead of requirements.md", async () => {
  const bugfix = "# Bugfix\n\n### Expected Behavior\n\n2.1 WHEN the input is empty THEN the system SHALL return an error.\n";
  const design = `${DESIGN}`.replace("1.1, 1.2", "2.1");
  const result = await runCheck({ "bug-spec": spec({ "requirements.md": null, "bugfix.md": bugfix, "design.md": design }) });
  assert.equal(result.status, 0, result.output);
});

test("a folder without requirements.md and bugfix.md is reported", async () => {
  const result = await runCheck({ "example-spec": spec({ "requirements.md": null }) });
  assert.equal(result.status, 1);
  assert.match(result.output, /example-spec: requirements\.md or bugfix\.md is missing/);
});

test("files of other kinds, such as the configuration of a tool or a task list, are reported", async () => {
  for (const name of [".config.kiro", ".tool.json", "notes.txt", "tasks.md"]) {
    const result = await runCheck({ "example-spec": spec({ [name]: "{}" }) });
    assert.equal(result.status, 1, name);
    assert.match(result.output, new RegExp(`example-spec: unexpected file ${name.replace(".", "\\.")}`));
  }
});

test("names of tools and their concepts are reported", async () => {
  const terms = ["Kiro", "Claude", "Anthropic", "Copilot", "Codex", "Windsurf", "agent://planner", "bundled://goal", "steering file", "Podman"];
  for (const term of terms) {
    const result = await runCheck({ "example-spec": spec({ "design.md": `${DESIGN}\nSee ${term} for details.\n` }) });
    assert.equal(result.status, 1, term);
    assert.match(result.output, /example-spec\/design\.md:\d+: tool-specific term "/, term);
  }
});

test("a JSON block with an execution plan is reported", async () => {
  const design = `${DESIGN}\n\`\`\`json\n{ "waves": [ { "id": 0 } ] }\n\`\`\`\n`;
  const result = await runCheck({ "example-spec": spec({ "design.md": design }) });
  assert.equal(result.status, 1);
  assert.match(result.output, /tool-specific term "waves"/);
});

test("notes about a local state are reported", async () => {
  for (const note of ["built on the local branch of the author", "This is not yet pushed.", "It is not yet merged."]) {
    const result = await runCheck({ "example-spec": spec({ "design.md": `${DESIGN}\n${note}\n` }) });
    assert.equal(result.status, 1, note);
    assert.match(result.output, /local state/, note);
  }
});

test("branch names are reported, paths and words with a slash are not", async () => {
  const bad = await runCheck({ "example-spec": spec({ "design.md": `${DESIGN}\nBuilt on \`feat/api-error-format\`.\n` }) });
  assert.equal(bad.status, 1);
  assert.match(bad.output, /branch name "feat\/api-error-format"/);
  const fine = await runCheck({
    "example-spec": spec({ "design.md": `${DESIGN}\nSee \`backend/openinvento/views.py\`, \`docs/index\` and the GET/POST methods.\n` }),
  });
  assert.equal(fine.status, 0, fine.output);
});

test("a reference to a criterion that does not exist is reported", async () => {
  const design = DESIGN.replace("1.1, 1.2", "1.1, 1.9");
  const result = await runCheck({ "example-spec": spec({ "design.md": design }) });
  assert.equal(result.status, 1);
  assert.match(result.output, /example-spec\/design\.md:\d+: requirement 1\.9 does not exist/);
});

test("every reference of every property is checked", async () => {
  const design = `${DESIGN}\n**Validates: Requirements 1.1, 3.4**\n`;
  const result = await runCheck({ "example-spec": spec({ "design.md": design }) });
  assert.equal(result.status, 1);
  assert.match(result.output, /requirement 3\.4 does not exist/);
});

test("references to a task list or to task numbers are reported", async () => {
  for (const text of ["See tasks.md for the plan.", "This is done in task 4.2.", "Prerequisite: tasks 1 and 2 of the other spec.", "Confirmed by tests in the task list.", "The replacing spec adjusts them in its first test task."]) {
    const result = await runCheck({ "example-spec": spec({ "design.md": `${DESIGN}\n${text}\n` }) });
    assert.equal(result.status, 1, text);
    assert.match(result.output, /refers to tasks, which are not part of the specs/, text);
  }
});

test("a requirement that talks about a task of a user is not a reference to the task list", async () => {
  const requirements = `${REQUIREMENTS}3. THE Backend SHALL list the tasks of a user and the task count.\n`;
  const result = await runCheck({ "example-spec": spec({ "requirements.md": requirements }) });
  assert.equal(result.status, 0, result.output);
});

test("every problem of every folder is reported", async () => {
  const result = await runCheck({
    "one-spec": spec({ "design.md": null }),
    "two-spec": spec({ "design.md": `${DESIGN}\nKiro\n` }),
  });
  assert.equal(result.status, 1);
  assert.match(result.output, /one-spec: design\.md is missing/);
  assert.match(result.output, /two-spec\/design\.md/);
});

test("the specifications of this repository pass", () => {
  const result = spawnSync(process.execPath, [script], { encoding: "utf8" });
  assert.equal(result.status, 0, `${result.stdout}${result.stderr}`);
});
