#!/usr/bin/env node
// Install skills from this repository into a Claude Code skills folder. No dependencies.
//
//   npx github:kadurenu1208/fde-training-renuka                       list skills and bundles
//   npx github:kadurenu1208/fde-training-renuka prior-auth             install a bundle into ./.claude/skills
//   npx github:kadurenu1208/fde-training-renuka insurance-claim-assistant --global   into ~/.claude/skills
//   ... --dir <path>      install into another folder (e.g. .agents/skills)
//   ... --force           overwrite skills that are already installed

"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");

const SKILLS_DIR = path.join(__dirname, "..", "skills");
const BUNDLES = {
  "prior-auth": ["prior-auth-reviewer", "pa-patient-record-examiner", "pa-payer-policy-analyst", "pa-criteria-recommender"],
};
// Test fixtures and run outputs stay in the repo; they are not needed to use a skill.
const SKIP = new Set(["evals", "node_modules", ".DS_Store"]);

function available() {
  return fs.readdirSync(SKILLS_DIR, { withFileTypes: true })
    .filter((d) => d.isDirectory() && fs.existsSync(path.join(SKILLS_DIR, d.name, "SKILL.md")))
    .map((d) => d.name).sort();
}

function version(skill) {
  const m = fs.readFileSync(path.join(SKILLS_DIR, skill, "SKILL.md"), "utf8").match(/Skill version:\s*\**([\d.]+)/);
  return m ? m[1] : "unversioned";
}

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    if (SKIP.has(entry.name)) continue;
    const s = path.join(src, entry.name), d = path.join(dst, entry.name);
    if (entry.isDirectory()) copyDir(s, d);
    else if (entry.isFile()) fs.copyFileSync(s, d);
  }
}

function main(argv) {
  const flags = new Set(argv.filter((a) => a.startsWith("--")));
  const dirIdx = argv.indexOf("--dir");
  const names = argv.filter((a, i) => !a.startsWith("--") && argv[i - 1] !== "--dir");
  const skills = available();

  if (names.length === 0) {
    console.log("Skills:");
    for (const s of skills) console.log(`  ${s}  (v${version(s)})`);
    console.log("Bundles:");
    for (const [b, list] of Object.entries(BUNDLES)) console.log(`  ${b}: ${list.join(", ")}`);
    console.log("\nUsage: npx github:kadurenu1208/fde-training-renuka <skill|bundle>... [--global | --dir <path>] [--force]");
    return 0;
  }

  const wanted = names.flatMap((n) => BUNDLES[n] || [n]);
  const unknown = wanted.filter((n) => !skills.includes(n));
  if (unknown.length) {
    console.error(`Unknown skill(s): ${unknown.join(", ")}. Run without arguments to list them.`);
    return 1;
  }

  const target = dirIdx >= 0 ? path.resolve(argv[dirIdx + 1])
    : flags.has("--global") ? path.join(os.homedir(), ".claude", "skills")
    : path.resolve(".claude", "skills");

  for (const skill of wanted) {
    const dst = path.join(target, skill);
    if (fs.existsSync(dst) && !flags.has("--force")) {
      console.log(`skip  ${skill}: already installed at ${dst} (use --force to overwrite)`);
      continue;
    }
    fs.rmSync(dst, { recursive: true, force: true });
    copyDir(path.join(SKILLS_DIR, skill), dst);
    console.log(`ok    ${skill} v${version(skill)} -> ${dst}`);
  }
  return 0;
}

process.exitCode = main(process.argv.slice(2));
