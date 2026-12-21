# Building ReconAgent with Claude Code (spec-driven)

You write and approve specs; Claude Code writes the code one spec at a time; tests prove each spec is done.

## 0. One-time setup

1. Copy this kit into your project folder so it looks like:
   ```
   reconagent/
   ├─ CLAUDE.md
   ├─ specs/00-product.md … 10-deployment.md
   └─ docs/claude-code-workflow.md   (this file)
   ```
2. Also save the two Claude Docs into `docs/` as Markdown (export them): `docs/brief.md` (ReconAgent brief) and `docs/build-plan.md`.
3. Clone the reference repos OUTSIDE the project: `C:\dev\reference\` (see build plan Step 1).
4. Install Claude Code (check the current install command at docs.claude.com) and run `claude` inside `C:\dev\reconagent`.
5. Commit: `git add . && git commit -m "docs: product spec and feature specs"`.

## 1. The loop for every spec

Do this for specs 01 → 10 in order. One spec = one branch = one Claude Code session (start a fresh session with `/clear` between specs so context stays small).

```
git checkout -b spec/0N-name
```

**Step A — Plan (no code yet).** Switch Claude Code to plan mode (Shift+Tab until it says plan mode), then paste:

> Read CLAUDE.md, specs/00-product.md and specs/0N-name.md. Look at the current code. Give me a plan for this spec: files you will create or change, the order of work, the tests you will write for each acceptance criterion, and anything in the spec that is unclear or conflicts with existing code. Do not write code yet.

Read the plan. If something is wrong, fix the **spec file first**, then ask for a new plan. Approve when happy.

**Step B — Build in small chunks.**

> Implement the first 2 tasks from specs/0N-name.md. Write the tests first, then the code. Run the tests and show me the output. Tick the tasks in the spec when they pass.

Repeat for the next tasks. After each chunk: read the diff, run the app yourself, commit:

```
git add -A && git commit -m "feat(0N): <what>"
```

**Step C — Verify the spec.**

> Go through every acceptance criterion in specs/0N-name.md. For each one, show the test or command that proves it and its output. List anything that is not met.

Fix gaps, run the full test suite once, then merge:

```
git checkout main && git merge spec/0N-name && git push
```

## 2. Useful prompts

**Porting notes (before spec 03):**
> Read the code in C:\dev\reference\invoice-to-pay-agent. Write docs/porting-notes.md listing: where its Pydantic schemas, matching logic, duplicate logic and LangGraph approval interrupt live; which parts fit specs/03 and specs/05 and which don't; and which sample PDFs and tests we can reuse. Don't copy any code yet.

**Learning a pattern from an unlicensed repo (read only):**
> Read how C:\dev\reference\Reconcile sets up the LangGraph Postgres checkpointer and resumes after interrupt(). Explain the pattern in your own words. Do not copy its code; we will write our own following specs/05.

**When tests fail:**
> These tests fail: <paste>. Find the root cause. Don't change the test unless the test contradicts the spec — if so, tell me which rule.

**When you want a change to a spec:**
> I want to change <thing>. Update specs/0N-name.md (and 00-product.md if a rule changes), show me the diff, and list code that will need to change. Don't change code yet.

**Review before merge:**
> Review the diff on this branch against CLAUDE.md's hard architecture rules. List any violation (LLM doing math, status changed outside transition_status, missing role check, float money, secrets).

## 3. Rules that keep this working

- **The spec wins.** If the code and the spec disagree, either fix the code or deliberately edit the spec. Never let them drift.
- **Small steps.** 1–3 tasks per prompt. Big prompts produce big, hard-to-review diffs.
- **Read every diff.** You must be able to explain every file in your viva/interview.
- **Fake LLMs in tests.** Real model calls only when you run the app or evals by hand. Keeps cost near zero.
- **Commit often**, after each passing chunk. If Claude Code goes wrong, `git restore .` and re-prompt.
- **Keep a dev log** (`docs/dev-log.md`): date, spec, what was built, problems, decisions. Great material for your MIS report.

## 4. Suggested schedule (part time)

| Week | Specs |
|---|---|
| 1 | 01 foundation, 02 data and auth |
| 2 | 03 deterministic core |
| 3 | 04 intake and extraction |
| 4 | 05 invoice graph and workflow |
| 5 | 06 frontend core |
| 6 | 07 bank reconciliation |
| 7 | 08 insights and dashboard |
| 8 | 09 evals (can be trimmed), 10 deployment, report and demo video |

If time is short, the minimum complete project is specs 01–06 + 10. Specs 07–09 are what make it stand out.
