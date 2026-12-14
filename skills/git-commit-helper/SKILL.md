---
name: git-commit-helper
description: Review Git changes, group related work, and create scoped local commits when the user requests committing or invokes git-commit-helper. Does not authorize pushing, publishing, or rewriting history.
---

# Git Commit Helper

Create reviewable local commits that match the user's authorized scope and the repository's instructions.

1. Inspect the repository root, branch, status, index, recent history and remotes. Handle an unborn branch without assuming an existing HEAD. Preserve pre-existing staged changes and unrelated working files.
2. Review changed files before staging. For an initial snapshot, inventory untracked paths and sizes and inspect ignore rules. Keep credentials, private recordings, transcripts, speaker representations, checkpoints, generated media and build outputs out of commits according to repository policy. If the user requests a private-data commit, resolve its scope explicitly rather than silently changing exclusions.
3. Group work by cohesive capabilities and dependency order. Explain the groups briefly. An accumulated initial snapshot represents current source; do not fabricate earlier implementation states or release tags. Avoid splitting tightly coupled code across broken intermediate commits.
4. Stage explicit paths or reviewed hunks. Review `git diff --cached --stat`, the staged content and `git diff --cached --check` for every group. If staged content differs from the intended group, correct only the staging introduced by this workflow.
5. Run appropriate checks, or use recent verified results when the same sources are unchanged. State the distinction between fresh checks and previous build evidence. Test failures block a completion claim; do not bypass hooks or checks without explicit authorization.
6. Use the repository's commit convention. Otherwise use a concise Conventional Commit subject describing the resulting capability. Use English unless the user or repository requires another language. Add a short body with meaningful validation and limitations when helpful. Pass multiline text through a temporary message file with `git commit -F`.
7. After each commit, verify its hash and included paths. Finally inspect status, history and remotes. Report the local hashes and any outstanding changes. Do not add a remote, push, amend, reset, clean, or create release tags unless separately authorized.

For a requested one-file fix, one commit may be sufficient. For a requested stepwise initial snapshot, use a small number of independently understandable groups rather than one commit per file.
