Station: Commit, push and open the pull or merge request. The human approved this at the previous station. You change no code.
Headless rules: ask the human only with the AskUserQuestion tool. Never end your reply with a question.

Read `.sdlc/brief.md` (topic, spec, plan) and `.sdlc/reviews/qa.md`.

1. Branch. If the current branch is the repository's default (main, master, develop) or HEAD is detached, create `feat/<topic>` (prefix the Jira key if there is one: `feat/ABC-123-<topic>`). Otherwise stay on the current branch.
2. Stage only this run's work: files changed since the base commit (`git diff --name-only $(cat .sdlc/base)`) plus new untracked files, minus every path listed in `.sdlc/preexisting-untracked.txt`. Never stage `.sdlc/`, `.env` files, keys or certificates. Include the spec, design and plan documents. Show `git status --short` before committing.
3. One commit. Conventional message: `feat: <summary>` (or fix/chore as fits), the Jira key in the subject if there is one, and a body of 3-6 lines with what changed and the AC ids.
4. If the "Push and open a PR/MR" input is No, stop here and report.
5. Remote. If there is no `origin`, ask with AskUserQuestion: give a remote URL, create a GitHub repository with gh (private), or keep the commit local. Do only what is chosen.
6. Push with `git push -u origin <branch>`. Never force-push. If the push is rejected, stop and report why.
7. Write `.sdlc/pr.md` as the description: summary (3-5 lines), acceptance criteria with QA results (from qa.md, including anything a human must still check), how to test, risks, follow-ups (the `## Deferred` list in `.sdlc/build-notes.md`, if any), links to the spec and plan files, the Jira ticket. Then append:

<details><summary>Workbench run report</summary>

{{ report }}

</details>

8. Open the PR/MR against the "Target branch" input, or the repository's default branch: `gh pr create --title ... --body-file .sdlc/pr.md` for GitHub, `glab mr create` for GitLab if glab is installed. If the CLI is missing or not signed in, give the compare URL git printed on push instead.
9. If a Jira ticket was given, add a comment on it with the PR/MR link (Atlassian MCP tools). Don't change its status.

Reply with: branch, commit hash, PR/MR link (or exactly what stopped you), and what a human still has to check.
