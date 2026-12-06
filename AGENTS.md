# cRAG project instructions

## GitHub synchronization

The user authorized creating a private GitHub repository for this working project and pushing its latest source when they explicitly request an update. In this project, a request such as 「更新 GitHub」 or 「push 最新版本」 means: review all project changes, exclude secrets and private runtime data, run the relevant checks, create an informative commit, and push to the configured `github` remote's `main` branch. A bare 「更新」 has the same meaning when the context clearly refers to GitHub synchronization. This standing authorization does not require another confirmation for each ordinary commit/push.

Keep the original author's `origin` remote unchanged. Do not push to `origin` for this workflow. The user's private repository is https://github.com/Twicky123/cRAG and uses a separate `github` remote. The working branch can remain `feature/sqlite-hnsw`; push its current HEAD with `git push github HEAD:main`. Never force-push or overwrite divergent remote commits; fetch and inspect first.

Publish source, tests, architecture documents, diagrams and experiment results. Keep API keys, tokens, .env files, local SQLite databases, chat history, cookies, original user attachments and logs out of Git. Preserve upstream LICENSE and attribution. Do not add GitHub credentials to repository files. Report the target repository, new commit and push result after each requested update. Do not schedule or continuously push in the background.

See docs/github-sync.md for the initial setup and commands.
