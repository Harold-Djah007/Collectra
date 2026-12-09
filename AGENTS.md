# Collectra repository instructions

## Resume work

- Read [DEVELOPMENT_HANDOVER.md](DEVELOPMENT_HANDOVER.md) and [TASKS.md](TASKS.md). Use them as a checkpoint and verify the current remote branch, PR head, and CI status before editing.
- Inspect the worktree for existing edits. Preserve them and the active PR branches. Use an isolated branch or worktree for independent changes, and push only to the authorized development branch.
- Apply the existing [HQ instructions](collectra-hq/AGENTS.md) and [Android instructions](commcare-android/AGENTS.md) to their respective trees. Preserve more specific instructions in subdirectories.
- Before handing off, update both documents with the tested commit, run URLs, observed results, remaining blockers, and the next executable step. Mark queued checks as pending and distinguish historical evidence from the current head.

## Development and release boundaries

- Use synthetic data and isolated services for development and acceptance testing. Use Android emulators, Robolectric, and GitHub Actions for mobile testing.
- Preserve existing app behavior, production data, worker assignments, email branding, and approved configuration. Use approved read-only procedures for production evidence. Keep credentials, raw worker data, and backup contents out of Git and chat.
- Production writes or deployments require authorization and verified recovery evidence. Keep unverified changes in draft PRs. Use existing infrastructure and standard GitHub-hosted runners without provisioning paid resources.
