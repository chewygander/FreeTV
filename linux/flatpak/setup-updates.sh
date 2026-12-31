#!/usr/bin/env bash
# Run once as the repository owner on a normal Linux desktop, not as root.
set -euo pipefail
umask 077
repo=chewygander/FreeTV
for tool in gh gpg base64 awk; do
    command -v "$tool" >/dev/null || { echo "Missing $tool. On Fedora install gh and gnupg2 first."; exit 1; }
done
if ! gh auth status --hostname github.com >/dev/null 2>&1; then
    gh auth login --hostname github.com --git-protocol https --web
fi
owner=$(gh api user --jq .login)
[[ "${owner,,}" == chewygander ]] || { echo "Please sign into chewygander on GitHub."; exit 1; }
# Avoid overwriting an unrelated existing Pages site.
if page_type=$(gh api "repos/$repo/pages" --jq .build_type 2>/dev/null); then
    [[ "$page_type" == workflow ]] || { echo "Existing Pages uses another publishing source. Review Settings > Pages before proceeding."; exit 1; }
else
    gh api --method POST "repos/$repo/pages" -f build_type=workflow --silent
fi

# The key is created locally and sent directly into an encrypted Actions secret.
# Never print it, commit it or share it in chat.
existing=$(gh secret list --repo "$repo" --json name --jq '.[].name')
if grep -Fxq FREETV_FLATPAK_SIGNING_KEY <<< "$existing"; then
    gh variable get FREETV_FLATPAK_SIGNING_FINGERPRINT --repo "$repo" >/dev/null
    echo "Existing signing key retained."
else
    export GNUPGHOME="$HOME/.local/share/freetv-repo-signing"
    mkdir -p "$GNUPGHOME"
    chmod 700 "$GNUPGHOME"
    fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" && !seen++ {print $10}')
    if [[ -z "$fingerprint" ]]; then
        gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'freeTV Flatpak repository signing' rsa3072 sign 0
        fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" && !seen++ {print $10}')
    fi
    [[ "$fingerprint" =~ ^[A-F0-9]{40}$ ]]
    old=$(gh variable get FREETV_FLATPAK_SIGNING_FINGERPRINT --repo "$repo" 2>/dev/null || true)
    [[ -z "$old" || "$old" == "$fingerprint" ]] || { echo "Existing fingerprint differs. Restore your original signing key instead of rotating it."; exit 1; }
    gh variable set FREETV_FLATPAK_SIGNING_FINGERPRINT --repo "$repo" --body "$fingerprint"
    gpg --batch --pinentry-mode loopback --passphrase '' --export-secret-keys "$fingerprint" | base64 -w0 | gh secret set FREETV_FLATPAK_SIGNING_KEY --repo "$repo"
    echo "Signing secret created. Keep the private keyring at $GNUPGHOME securely backed up."
fi
gh workflow run build-flatpak.yml --ref main --repo "$repo"
echo "Build started: https://github.com/$repo/actions"
echo "After successful deployment, use https://chewygander.github.io/FreeTV/ for installation and future updates."
