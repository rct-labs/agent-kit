# agent-kit Contribution Guide

This is a **public monorepo** for reusable Antigravity plugins (`plugins/`) and standalone cross-project skills (`skills/`).

## Placement Rules

- **Plugins (`plugins/<name>/`)**: Multi-component bundles with `plugin.json` at the plugin root (plus optional root `hooks.json`, consolidated `rules/AGENTS.md` strictly `< 2,500` bytes, `skills/<name>/SKILL.md`, and `scripts/`).
- **Standalone Skills (`skills/<name>/`)**: Single-purpose reusable skills with `SKILL.md` (with YAML `name` and `description` frontmatter) plus optional `scripts/` and `references/`.
- **Do Not Place Here**: Single-project or private business skills containing proprietary workflows, internal hostnames, or credentials.

## Hygiene Rules (Public Repo)

- Never commit secrets, tokens, `.state/`, or hardcoded `/home/<user>` paths (use `~/` or relative paths).
- Store runtime/session state under `~/.local/state/<name>/` or temporary directories, never inside the repo.
- Write `plugin.json` `description` and `SKILL.md` frontmatter `description` cleanly (used to auto-generate `README.md`).

## Mandatory Checklist Before Committing

Run all three commands from the repository root after adding or updating any plugin or skill:

```bash
python3 ./scripts/sync_readme.py
./scripts/test_all.sh
./install.sh
```
