# Collectra repository instructions

## Resume work

- The shared checkpoint lives on `codex/safisana-launch-runbooks` in [draft PR #36](https://github.com/Harold-Djah007/Collectra/pull/36). Keep this branch available as the shared handover until the project is complete. Check the default branch too for newer instructions.
- When the user says “continue,” start by checking the worktree and fetching the remote. Review the latest open and recently merged PRs, then read the handover from its remote branch. Compare the relevant PR head and its checks with the recorded checkpoint before doing the next action.

```bash
git status --short --branch
git fetch origin
gh pr list --repo Harold-Djah007/Collectra --state all --limit 15
for path in AGENTS.md DEVELOPMENT_HANDOVER.md TASKS.md; do
    git show "origin/codex/safisana-launch-runbooks:$path"
done
```

- Read [DEVELOPMENT_HANDOVER.md](DEVELOPMENT_HANDOVER.md) and [TASKS.md](TASKS.md). Use them as a checkpoint and verify the current remote branch, PR head, and CI status before editing.
- Inspect the worktree for existing edits. Preserve them and the active PR branches. Use an isolated branch or worktree for independent changes, and push only to the authorized development branch.
- Apply the existing [HQ instructions](collectra-hq/AGENTS.md) and [Android instructions](commcare-android/AGENTS.md) to their respective trees. Preserve more specific instructions in subdirectories.

## Record and publish milestones

- After each meaningful milestone, record the changes, development branch, exact implementation commit, and PR in the handover. Include observed test results, failed or pending checks, unresolved work, and the next executable action with its prerequisites. Keep `TASKS.md` current and use UTC for checkpoint times.
- Commit and push verified source, tests, synthetic fixtures, and documentation to the authorized development branch or draft PR. Compare the remote head again before pushing and reconcile any newer commits. Use a normal push and confirm the published commit is on the remote.
- Update both handover documents on the shared branch and push that update. Keep earlier checkpoints in Git history. Use `git log -1 origin/codex/safisana-launch-runbooks -- DEVELOPMENT_HANDOVER.md TASKS.md` to find the documentation commit. Continue through project completion.

## Development and release boundaries

- CommCare remains Safisana's official collection platform until the approved December 31, 2026 cutover. Normal Collectra operations begin January 1, 2027. Rehearse reporting with synthetic submissions and reuse the existing Power BI model. Keep production integrations, SQL permissions and reporting settings unchanged pending explicit approval.
- Before approving a reporting batch, reconcile an independent source inventory against staging. Advance the verified boundary and release the batch only after the reconciliation gate passes. The exporter can report success and advance its own checkpoint after rejected SQL writes.

- Use synthetic data and isolated services for development and acceptance testing. Use Android emulators, Robolectric, and GitHub Actions for mobile testing. Never request access to a personal phone.
- Preserve existing app behavior, production data, worker assignments, email branding, and approved configuration. Use approved read-only procedures for production evidence. Keep credentials, raw worker data, backup contents, private transcripts, and generated builds out of Git and PRs. Keep credentials, raw worker data, and backup contents out of chat as well.
- Production writes or deployments require authorization and verified recovery evidence. Keep unverified changes in draft PRs. Use existing infrastructure and standard GitHub-hosted runners without provisioning paid resources.
