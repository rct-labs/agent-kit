---
name: evolve
description: >-
  Zero-argument on-demand advisor for mature, stable projects: runs fast read-only
  internal project recon, checks relevant external tech and ecosystem advances online,
  and proposes 3-5 pragmatic, high-ROI evolution suggestions. Optional trailing words
  narrow the focus (e.g., performance, security, UX, dependencies, AI).
---

# Project Evolution Advisor (`evolve`)

On-demand, read-only advisor for mature or stable repositories when you want to know *"what high-value improvements make sense next?"* without typing a long prompt.

## Invocation Modes

- **Zero-Argument Default Mode**: Running `/evolve` or `$evolve` with no extra text (or asking what to improve next) executes immediately with **zero clarifying questions**. It delivers a balanced mix across **Quick Wins**, **Dependency & Engineering Upgrades**, and **Capability / UX Ideas**.
- **Optional Focus Mode**: Any trailing words (`/evolve performance`, `/evolve 依赖`, `/evolve security`, `/evolve UX`, `/evolve AI`) tightly focus both the internal inspection and external searches on that angle.
- **Strict Read-Only Default**: Never modify project files or write temporary artifacts inside the target repository during the advisory pass. Only plan or edit after the user picks a suggestion.

---

## Workflow

### Step 1 — Fast Internal Recon (Read-Only)

Run the bundled snapshot script against the current workspace:

```bash
python3 ~/.agents/skills/evolve/scripts/recon_project.py --repo .
```

Then read the top sections of key project docs if present (`README.md`, `AGENTS.md`, `CLAUDE.md`, `CONTEXT.md`) to understand:
- Project purpose, active users/entrypoints, and stability boundaries
- Any documented constraints, architecture rules, or previously rejected directions (respect existing project memory and never re-propose rejected ideas)

If the user provided a focus topic, inspect only the relevant modules/configs for that topic.

### Step 2 — Targeted External Tech Radar

Run **2–4 focused web searches** anchored strictly to the project's **actual** frameworks, runtimes, core dependencies, or domain observed in Step 1:
- **Runtime & core framework releases**: recent stable versions, impactful new features, or upcoming EOL/deprecation warnings
- **Dependency health & security**: known CVEs, unmaintained libraries, or noticeably lighter modern replacements
- **Ecosystem & capability opportunities**: practical new tooling, workflow improvements, or domain-relevant capabilities (including lightweight AI/automation wins if applicable)

> If web search is offline or unavailable, explicitly state `External radar: unavailable` and base recommendations strictly on verified internal evidence without inventing release versions or dates.

### Step 3 — Synthesize 3–5 High-ROI Evolution Proposals

Apply **mature-project discipline**:
1. **Stability first**: Protect working behavior; avoid trend-chasing rewrites or "rewrite in X" proposals unless an existing dependency is truly EOL or broken.
2. **Evidence-backed only**: Every proposal must cite concrete internal evidence (file, dependency version, commit activity, or TODO) and, where applicable, the external signal from Step 2.
3. **No generic boilerplate**: Skip vague filler like "add more unit tests" or "improve documentation" unless tied to a specific observed gap or risk.
4. **Match the user's language** (Chinese or English).

### Output Format

Keep the response crisp and scannable:

1. **Project Snapshot (2–3 lines)**: Stack, activity cadence, stability posture, and external radar status (`checked` or `unavailable`).
2. **3–5 Prioritized Proposals**, each structured as:
   - **Title & Metadata**: `[Category]` | Effort: `S` / `M` / `L` | Risk: `Low` / `Medium`
   - **What & Why**: Concrete change grounded in observed internal evidence + external signal
   - **First Step**: Actionable starting point (specific file, dependency, or command)
3. **One-Line Next Action**: End with a single short prompt such as:
   `Reply with a number to start implementing, inspect deeper, or skip.`

---

## Companion Boundaries

- Use **`repo-hygiene`** when the user specifically wants a full clutter, dead-code, unused-dependency, or clone cleanup audit.
- Use **`project-scorecard`** when the user wants a formal multi-dimension architecture, security, and operations scorecard.
