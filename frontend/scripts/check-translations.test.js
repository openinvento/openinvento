import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./check-translations.js", import.meta.url));

async function runCheck(locales) {
  const directory = await mkdtemp(path.join(os.tmpdir(), "i18n-check-"));
  try {
    for (const [name, content] of Object.entries(locales)) {
      await writeFile(path.join(directory, `${name}.json`), JSON.stringify(content));
    }
    const result = spawnSync(process.execPath, [script], {
      env: { ...process.env, I18N_LOCALES_DIRECTORY: directory },
      encoding: "utf8",
    });
    return { status: result.status, output: `${result.stdout}${result.stderr}` };
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
}

test("passes when every locale has all keys of en.json", async () => {
  const result = await runCheck({
    en: { save: "Save", nested: { title: "Title" } },
    de: { save: "Speichern", nested: { title: "Titel" } },
  });
  assert.equal(result.status, 0, result.output);
});

test("reports a key that is missing in another locale", async () => {
  const result = await runCheck({
    en: { save: "Save", nested: { title: "Title" } },
    de: { save: "Speichern", nested: {} },
  });
  assert.equal(result.status, 1);
  assert.match(result.output, /de\.json: key "nested\.title" is missing/);
});

test("reports every missing key of every locale", async () => {
  const result = await runCheck({
    en: { save: "Save", saving: "Saving" },
    de: { save: "Speichern" },
    fr: {},
  });
  assert.equal(result.status, 1);
  assert.match(result.output, /de\.json: key "saving" is missing/);
  assert.match(result.output, /fr\.json: key "save" is missing/);
  assert.match(result.output, /fr\.json: key "saving" is missing/);
});

test("still reports a key that does not exist in en.json", async () => {
  const result = await runCheck({
    en: { save: "Save" },
    de: { save: "Speichern", extra: "Zusatz" },
  });
  assert.equal(result.status, 1);
  assert.match(result.output, /de\.json: key "extra" does not exist in en\.json/);
});

test("still reports different interpolation variables", async () => {
  const result = await runCheck({
    en: { hello: "Hello {{name}}" },
    de: { hello: "Hallo {{user}}" },
  });
  assert.equal(result.status, 1);
  assert.match(result.output, /interpolation variables for "hello" differ/);
});

test("the shipped locale files are complete", () => {
  const result = spawnSync(process.execPath, [script], { encoding: "utf8" });
  assert.equal(result.status, 0, `${result.stdout}${result.stderr}`);
});
