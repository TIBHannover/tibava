#!/usr/bin/env bash
# Stop hook: run Ruff (rules in pyproject.toml) on the Python files changed in the working tree.
# Findings block the stop once (exit 2, report on stderr) so Claude fixes them before finishing;
# a second stop in a row is let through, so it never loops. Missing ruff or git never blocks.
input=$(cat)
if printf '%s' "$input" | grep -Eq '"stop_hook_active"[[:space:]]*:[[:space:]]*true'; then
    exit 0
fi
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0

mapfile -t files < <(
    { git diff --name-only --diff-filter=d HEAD -- '*.py' 2>/dev/null
      git ls-files --others --exclude-standard -- '*.py' 2>/dev/null; } | sort -u
)
[ "${#files[@]}" -eq 0 ] && exit 0

out=$(uv run --frozen --no-sync ruff check --force-exclude --output-format concise -- "${files[@]}" 2>/dev/null)
[ $? -eq 1 ] || exit 0   # 0: clean; anything else: ruff missing or failed, don't block

{
    echo "Ruff reports problems in Python files changed in the working tree. Fix them before finishing (rules: pyproject.toml [tool.ruff.lint]):"
    echo "$out"
} >&2
exit 2
