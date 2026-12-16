# Git Basics

Git records the history of a project as a series of commits. Each commit is a snapshot of the files with an author, a date and a message.

## Three places a change can live

1. **Working directory**: the files as they are on disk.
2. **Staging area**: changes selected for the next commit with `git add`.
3. **Repository**: changes stored permanently with `git commit`.

`git status` shows what is where, and `git diff` shows unstaged changes line by line.

## Branches

A branch is a movable pointer to a commit. `git switch -c feature` creates a branch and moves to it. Work there does not affect `main` until it is merged.

## Merge or rebase

`git merge` joins two histories and may add a merge commit, keeping a true record of what happened. `git rebase` replays commits on top of another branch, giving a straight history but new commit IDs. Avoid rebasing commits that other people have already pulled.

## Undoing things

- `git restore file` discards unstaged changes to a file.
- `git restore --staged file` unstages a file but keeps the changes.
- `git revert <commit>` adds a new commit that undoes an earlier one. It is safe on shared branches.
- `git reset --hard <commit>` moves the branch and throws away later work. It is dangerous on shared branches.

If commits seem lost, `git reflog` lists where the branch has pointed recently, and they can often be recovered from there.

## Conflicts

A conflict appears when two branches changed the same lines. Git marks both versions in the file. Edit it to the desired result, remove the markers, run `git add` and finish the merge.

## Good commit messages

Start with a short summary in the imperative mood, such as "Fix login redirect". Use the body to explain why the change was needed, because the diff already shows what changed.
