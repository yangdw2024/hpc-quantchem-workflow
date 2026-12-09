import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as SkillPlugin from "../index.js";

const root = path.resolve(import.meta.dirname, "..");
const cli = path.join(root, "bin", "cli.js");

test("CLI --version, CITATION.cff sync, Antigravity 2.0 target path, Chinese/space --dir install & Cordis provider", async () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
  const cff = fs.readFileSync(path.join(root, "CITATION.cff"), "utf8");
  assert.match(cff, new RegExp(`version:\\s*"${pkg.version.replace(/\./g, "\\.")}"`));

  const verOut = execFileSync(process.execPath, [cli, "--version"], { encoding: "utf8" }).trim();
  assert.equal(verOut, pkg.version);

  const stJson = JSON.parse(execFileSync(process.execPath, [cli, "status", "--json"], { encoding: "utf8" }));
  assert.equal(stJson.ok, true);
  const agyTarget = stJson.data.targets.find((t) => t.id === "antigravity");
  assert.ok(agyTarget.dir.includes(path.join(".gemini", "config", "skills")), "Must target Antigravity 2.0 ~/.gemini/config/skills");

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "hpc-qc-测试 数据 (QA)-"));
  try {
    const dest = path.join(tmpDir, "skill-dest");
    execFileSync(process.execPath, [cli, "install", "--dir", dest], { encoding: "utf8" });
    assert.ok(fs.existsSync(path.join(dest, "SKILL.md")));
    assert.ok(fs.existsSync(path.join(dest, "scripts", "calc_ct_marcus.py")));
    execFileSync(process.execPath, [cli, "uninstall", "--dir", dest], { encoding: "utf8" });
    assert.equal(fs.existsSync(dest), false);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }

  let registered = null;
  SkillPlugin.apply({ skills: { registerProvider(fn) { registered = fn(); } } });
  assert.ok(registered);
  const items = await registered.list();
  assert.equal(items[0].name, "hpc-quantchem-workflow");
  const full = await registered.get();
  assert.ok(full.content.length > 100);
});
