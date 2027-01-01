# Installing the skills

These skills work in Claude Code. The installer copies skill folders into a Claude Code skills folder; it has no dependencies and needs Node.js 18 or later.

## Quick start

```bash
# See what is available
npx github:kadurenu1208/fde-training-renuka

# Install the prior-authorization team (4 skills) into the current project (.claude/skills/)
npx github:kadurenu1208/fde-training-renuka prior-auth

# Install one skill for every project on this machine (~/.claude/skills/)
npx github:kadurenu1208/fde-training-renuka insurance-claim-assistant --global
```

Restart Claude Code (or start a new session) so it picks up the new skills. Then ask, for example:

> Review prior authorization PA-123. The request and records are in ./pa-123/ and the payer policy is ./policy.md.

## Options

| Option | Effect |
|---|---|
| *(none)* | Install into `./.claude/skills/` (this project only) |
| `--global` | Install into `~/.claude/skills/` (all projects) |
| `--dir <path>` | Install into another folder, e.g. `.agents/skills` |
| `--force` | Overwrite a skill that is already installed |

Test fixtures (`evals/`) are not copied; clone the repository if you want to run the evals.

## Pinning a version

Install from a tag so everyone uses the same reviewed prompts:

```bash
npx github:kadurenu1208/fde-training-renuka#insurance-claim-assistant/v1.0.0 insurance-claim-assistant
```

## Bundles

| Bundle | Skills |
|---|---|
| `prior-auth` | `prior-auth-reviewer` (supervisor), `pa-patient-record-examiner`, `pa-payer-policy-analyst`, `pa-criteria-recommender` |

## Uninstall

Delete the skill's folder from `.claude/skills/` or `~/.claude/skills/`.

## Important

The prior-authorization and claims skills are training projects. They recommend; they do not decide. Use only synthetic or properly de-identified data, and keep a qualified human responsible for every adverse decision.
