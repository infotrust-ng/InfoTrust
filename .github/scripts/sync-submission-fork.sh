#!/usr/bin/env bash
# Apply the application changes of one push to infotrust-ng/InfoTrust main onto
# the public AI4Elections submission fork, as one commit on top of its main.
#
# Usage: sync-submission-fork.sh <product-dir> <fork-dir> <before-sha> <after-sha>
#   DRY_RUN=1      prepare and commit in <fork-dir> but do not push.
#   FORK_REMOTE=x  remote to push to (default origin); must point at the fork.
#
# The fork is a public hackathon submission: it must never receive internal
# agent/release material, credentials, or its own README/render.yaml/.gitignore
# from the product (those are fork-specific). Anything the rules below cannot
# classify safely is HELD: the job fails without pushing, and a human syncs it.
set -euo pipefail

PRODUCT=$1 FORK=$2 BEFORE=$3 AFTER=$4
FORK_BRANCH=${FORK_BRANCH:-main}
summary() { if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then echo "$*" >> "$GITHUB_STEP_SUMMARY"; fi; echo "$*"; }
hold() { summary "### Sync held — not pushed"; summary "$1"; shift; for line in "$@"; do summary "- \`$line\`"; done; exit 1; }

if [[ ! $BEFORE =~ ^[0-9a-f]{40}$ || $BEFORE =~ ^0+$ ]]; then
  hold "No previous commit to diff from (new branch or force-push). Sync this range by hand." "$BEFORE"
fi

# Never synced: internal material, and files the fork keeps its own version of.
EXCLUDE=(
  ':(exclude)AGENTS.md'
  ':(exclude)multi-agent-orchestrator'
  ':(exclude)blockchain/AGENT_BRIEF.md'
  ':(exclude)backend/app/modules/ai/INTEGRATION_RELEASE.md'
  ':(exclude)backend/app/modules/ai/QA_PRODUCTION_READINESS.md'
  ':(exclude)Docs/PRODUCTION_RELEASE_RUNBOOK.md'
  ':(exclude,glob)Docs/ADR-*.md'
  ':(exclude)Docs/EVIDENCE_PHASE_STATUS.md'
  ':(exclude)Docs/AZURE_MIGRATION.md'
  ':(exclude,glob)Docs/*.pdf'
  ':(exclude)README.md'
  ':(exclude)Docs/DEPLOYMENT.md'
  ':(exclude)render.yaml'
  ':(exclude)render.yml'
  ':(exclude)railway.json'
  ':(exclude)railway.toml'
  ':(exclude).gitignore'
  ':(exclude).github/workflows/sync-submission-fork.yml'
  ':(exclude).github/scripts/sync-submission-fork.sh'
)
FORK_SPECIFIC=(README.md Docs/DEPLOYMENT.md render.yaml render.yml railway.json railway.toml .gitignore)

git -C "$PRODUCT" cat-file -e "$BEFORE^{commit}"
git -C "$PRODUCT" cat-file -e "$AFTER^{commit}"
changes=$(git -C "$PRODUCT" diff --name-status --no-renames "$BEFORE" "$AFTER" -- . "${EXCLUDE[@]}")

# 1. Internal-looking or secret-looking paths are never published automatically.
banned=$(printf '%s\n' "$changes" | cut -f2- | grep -i -E \
  '(runbook|parity|manifest\.sha256|agent_brief|agentmeeting|orchestrator|integration_release|readiness|handover|private|(^|/)\.env$|\.pem$|\.key$|\.p12$|\.sqlite3?$|\.dump$|\.sql\.gz$)' || true)
[ -z "$banned" ] || hold "These paths look internal or sensitive:" $banned

# 2. New files are published automatically only inside the application trees.
added_elsewhere=$(printf '%s\n' "$changes" | awk -F'\t' '$1=="A"{print $2}' \
  | grep -v -E '^(backend|frontend|blockchain)/|^docs/submission/' || true)
[ -z "$added_elsewhere" ] || hold "New files outside backend/, frontend/, blockchain/ and docs/submission/ need a human decision:" $added_elsewhere

# 3. No credential patterns in added lines.
secrets=$(git -C "$PRODUCT" diff "$BEFORE" "$AFTER" -- . "${EXCLUDE[@]}" | grep '^+' | grep -c -I -E \
  'AIza[0-9A-Za-z_-]{35}|sk-[A-Za-z0-9]{32,}|sk_(live|test)_[0-9A-Za-z]{20,}|ghp_[A-Za-z0-9]{36}|github_pat_|xox[baprs]-|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|sb_secret_[A-Za-z0-9]' || true)
[ "$secrets" = "0" ] || hold "Added lines match $secrets credential pattern(s); review before publishing." "$BEFORE..$AFTER"

# Fork-specific files changed in the product: not copied, flagged for a human.
for f in "${FORK_SPECIFIC[@]}"; do
  if ! git -C "$PRODUCT" diff --quiet "$BEFORE" "$AFTER" -- "$f"; then
    summary "Note: \`$f\` changed in the product but is fork-specific; update the fork's copy by hand if needed."
  fi
done

if [ -z "$changes" ]; then
  summary "Nothing to sync for $BEFORE..$AFTER (only excluded or fork-specific files changed)."
  exit 0
fi

patch=$(mktemp)
git -C "$PRODUCT" diff --binary --no-renames "$BEFORE" "$AFTER" -- . "${EXCLUDE[@]}" > "$patch"
# Strict apply: if the fork's copy of any file differs from the product's
# BEFORE state (someone edited it in the fork), refuse instead of overwriting.
apply_err=$(mktemp)
if ! git -C "$FORK" apply --index --check "$patch" 2>"$apply_err"; then
  hold "The fork has drifted from the product for these files; reconcile by hand:" \
    $(grep -o -E "patch failed: [^:]+|[^ ]+: does not exist in index|[^ ]+: already exists in index|[^ ]+: patch does not apply" "$apply_err" \
      | sed -E 's/^patch failed: //; s/: (does not exist in index|already exists in index|patch does not apply)$//' | sort -u)
fi
git -C "$FORK" apply --index "$patch"

short=$(git -C "$PRODUCT" rev-parse --short=7 "$AFTER")
{
  echo "Sync InfoTrust application from the development repository ($short)"
  echo
  echo "Automatic sync of infotrust-ng/InfoTrust main $(git -C "$PRODUCT" rev-parse --short=7 "$BEFORE")..$short."
  echo "Fork-specific files (README.md, Docs/DEPLOYMENT.md, render.yaml, .gitignore) and internal material are not copied."
  echo
  git -C "$PRODUCT" log --first-parent --format='- %h %s' "$BEFORE..$AFTER"
} > "$patch.msg"
git -C "$FORK" -c user.name="infotrust-sync[bot]" -c user.email="infotrust-sync@users.noreply.github.com" \
  commit -q -F "$patch.msg"

summary "Prepared fork commit $(git -C "$FORK" rev-parse --short HEAD) from $short:"
printf '%s\n' "$changes" | sed 's/^/    /'
if [ "${DRY_RUN:-0}" = "1" ]; then
  summary "DRY_RUN=1: not pushed."
  exit 0
fi
remote=${FORK_REMOTE:-origin}
url=$(git -C "$FORK" remote get-url "$remote")
# Refuse to push anywhere but the submission fork (a local worktree's "origin"
# could be the product repository itself).
[[ $url =~ [:/]infotrust-ng/InfoTrust-AI4Elections(\.git)?$ ]] || hold "Remote '$remote' is not the submission fork; refusing to push." "$url"
git -C "$FORK" push "$remote" "HEAD:$FORK_BRANCH"
summary "Pushed to the submission fork's $FORK_BRANCH."
