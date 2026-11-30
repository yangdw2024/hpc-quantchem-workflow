#!/usr/bin/env bash
# One-line macOS/Linux installer for hpc-quantchem-workflow (no Node.js required)
# Usage: curl -fsSL https://raw.githubusercontent.com/yangdw2024/hpc-quantchem-workflow/main/scripts/install.sh | bash
set -euo pipefail

REPO="yangdw2024/hpc-quantchem-workflow"
SKILL_NAME="hpc-quantchem-workflow"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Downloading $REPO..."
curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" | tar -xz -C "$TMP_DIR"
SRC_ROOT="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
SKILL_SRC="$SRC_ROOT"

TARGETS=()
for root in "$HOME/.dsh" "$HOME/.claude" "$HOME/.codex" "$HOME/.cursor" "$HOME/.agents" "$HOME/.gemini/antigravity"; do
  if [ -d "$root" ]; then
    TARGETS+=("$root/skills/$SKILL_NAME")
  fi
done
if [ "${#TARGETS[@]}" -eq 0 ]; then
  TARGETS=("$HOME/.dsh/skills/$SKILL_NAME" "$HOME/.agents/skills/$SKILL_NAME")
fi

ITEMS=("SKILL.md" "references" "scripts" "LICENSE")
for dest in "${TARGETS[@]}"; do
  rm -rf "$dest"
  mkdir -p "$dest"
  for item in "${ITEMS[@]}"; do
    if [ -e "$SKILL_SRC/$item" ]; then
      cp -R "$SKILL_SRC/$item" "$dest/$item"
    fi
  done
  echo "[ok] Installed $SKILL_NAME -> $dest"
done

echo ""
echo "Done! Open a new session in DSH / Claude Code / Codex / Cursor / Antigravity to use /$SKILL_NAME."
