#!/usr/bin/env bash
# Rename the project (working name "Kerux") everywhere: file contents, env-key prefix, directories.
#   scripts/rename.sh <newname>            e.g. scripts/rename.sh talaria
# Run from a clean git tree; review `git diff` afterwards. GitHub repo path (fzmhd1/kerux) is renamed too.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

new="${1:-}"
[[ "$new" =~ ^[a-z][a-z0-9-]{1,30}$ ]] || { echo "usage: $0 <newname>  (lowercase, digits, hyphens)"; exit 2; }
if ! git diff --quiet || ! git diff --cached --quiet; then echo "git tree not clean — commit or stash first"; exit 1; fi

old="kerux"
Old="Kerux"; New="$(tr '[:lower:]' '[:upper:]' <<< "${new:0:1}")${new:1}"
OLD="KERUX"; NEW="$(tr '[:lower:]' '[:upper:]' <<< "$new")"

files="$(git ls-files | grep -v -E '^(LICENSE|scripts/rename.sh)$')"
while IFS= read -r f; do
  [[ -n "$f" ]] || continue
  LC_ALL=C sed -i.bak -e "s/${OLD}/${NEW}/g" -e "s/${Old}/${New}/g" -e "s/${old}/${new}/g" "$f"
  rm -f "$f.bak"
done <<< "$files"

git mv "profile/skills/${old}-operator" "profile/skills/${new}-operator"
git mv "bin/${old}" "bin/${new}"
git mv "${old}.lock" "${new}.lock"
git mv "deploy/aws/cloudformation/${old}-ec2.yaml" "deploy/aws/cloudformation/${new}-ec2.yaml"

echo "Renamed ${Old} → ${New}. Review with: git status && git diff"
echo "Also rename: the local directory, the GitHub repository, and the Slack app display name."
