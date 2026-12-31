#!/usr/bin/env bash
# Build and verify a signed, deployable update repository from a tested build.
set -euo pipefail
umask 077
source_repo=$(realpath "${1:-repo}")
site=$(realpath -m "${2:-flatpak-site}")
ref=app/io.github.chewygander.FreeTV/x86_64/master
base=https://chewygander.github.io/FreeTV
[[ -d "$source_repo" && ! -e "$site" ]] || { echo "Expected source repo and a new destination directory" >&2; exit 1; }
export GNUPGHOME=$(mktemp -d)
trap 'gpgconf --kill gpg-agent 2>/dev/null || true; rm -rf -- "$GNUPGHOME"' EXIT

publish=false
if [[ -n "${FREETV_FLATPAK_SIGNING_KEY:-}" ]]; then
    printf '%s' "$FREETV_FLATPAK_SIGNING_KEY" | base64 --decode | gpg --batch --import
    unset FREETV_FLATPAK_SIGNING_KEY
    publish=true
else
    # Validate repository creation/install even before the owner sets a key.
    gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'freeTV CI test key (not for publication)' rsa2048 sign 1d
fi
fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" && !seen++ {print $10}')
[[ "$fingerprint" =~ ^[A-F0-9]{40}$ ]] || { echo "Signing fingerprint unavailable" >&2; exit 1; }
if [[ "$publish" == true && "$fingerprint" != "${FREETV_FLATPAK_SIGNING_FINGERPRINT:-}" ]]; then
    echo "Refusing to publish: signing key fingerprint does not match the configured public fingerprint." >&2
    exit 1
fi
# GitHub Pages must read the exported files; the keyring remains private.
umask 022
mkdir -p "$site/repo"
ostree --repo="$site/repo" init --mode=archive-z2
flatpak build-commit-from --src-repo="$source_repo" --src-ref="$ref" \
    --untrusted --timestamp=NOW --gpg-sign="$fingerprint" --gpg-homedir="$GNUPGHOME" \
    --no-update-summary "$site/repo" "$ref"
flatpak build-update-repo --title=freeTV --default-branch=master \
    --gpg-sign="$fingerprint" --gpg-homedir="$GNUPGHOME" \
    --generate-static-deltas "$site/repo"

gpg --batch --export "$fingerprint" > "$site/freetv.gpg"
key=$(base64 -w0 < "$site/freetv.gpg")
cat > "$site/freetv.flatpakrepo" <<REPO
[Flatpak Repo]
Title=freeTV
Url=$base/repo/
Homepage=https://github.com/chewygander/FreeTV
Comment=Official freeTV Linux updates
Description=Signed freeTV Linux packages for Fedora and Bazzite
DefaultBranch=master
GPGKey=$key
REPO
cat > "$site/freetv.flatpakref" <<REF
[Flatpak Ref]
Name=io.github.chewygander.FreeTV
Title=freeTV
Branch=master
Url=$base/repo/
SuggestRemoteName=freetv
IsRuntime=false
RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo
GPGKey=$key
REF
cat > "$site/index.html" <<HTML
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>freeTV Linux updates</title></head>
<body><h1>freeTV for Linux</h1><p>Official signed Flatpak repository.</p><p><a href="freetv.flatpakref">Install freeTV</a> · <a href="freetv.flatpakrepo">Add the update repository</a></p><p>Existing bundle users: <a href="https://github.com/chewygander/FreeTV/blob/main/linux/flatpak/README.md#automatic-updates">one-time migration instructions</a>.</p><p>Signing fingerprint: <code>$fingerprint</code></p><p><a href="https://github.com/chewygander/FreeTV">Source and standalone builds</a></p></body></html>
HTML

# Test a real trusted remote installation of the signed commit. Do not use
# --no-gpg-verify. This detects invalid summaries, signatures, and missing refs.
flatpak remote-add --user --gpg-import="$site/freetv.gpg" freetv-ci "file://$site/repo"
flatpak install --user --noninteractive --reinstall freetv-ci "$ref"
[[ $(flatpak info --user --show-origin io.github.chewygander.FreeTV) == freetv-ci ]]
[[ $(flatpak info --user --show-commit io.github.chewygander.FreeTV) == "$(flatpak remote-info --user --show-commit freetv-ci "$ref")" ]]
echo "Signed remote install and origin verified."
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf 'publish=%s\n' "$publish" >> "$GITHUB_OUTPUT"
fi
if [[ "$publish" == false ]]; then
    echo "::notice::Signed repository tested with temporary CI key. Publication awaits owner signing secret."
fi
