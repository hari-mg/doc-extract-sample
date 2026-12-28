#!/bin/bash
# Puts the Cloudflare Workers AI key into Google's Secret Manager. Run by the owner, who pastes the key:
# it is not shown, not written to a file and not in any command line, and it is stored only if Cloudflare takes it.
#   bash deploy/store_cloudflare_key.sh <cloudflare account id>
set -u

account="${1:-}"
gcloud="${GCLOUD:-$(command -v gcloud || echo "$HOME/google-cloud-sdk/bin/gcloud")}"
stop() { echo "$1 Nothing was stored."; exit 1; }

[[ "$account" =~ ^[0-9a-f]{32}$ ]] || stop "Give the Cloudflare account id (32 letters and digits) after the file name."

echo "Paste the Cloudflare key, then press Return. Nothing will appear as you paste."
key=""
read -rs key
echo
[[ "$key" =~ ^[A-Za-z0-9_-]{30,200}$ ]] || stop "That does not look like a Cloudflare key."

# A free look at the account's Workers AI models: it passes only with a key that may use Workers AI there.
status="$(printf 'Authorization: Bearer %s\n' "$key" |
  curl -sS -o /dev/null -w '%{http_code}' --max-time 20 -H @- \
    "https://api.cloudflare.com/client/v4/accounts/$account/ai/models/search?per_page=1")"
[[ "$status" == "200" ]] || stop "Cloudflare did not take the key (answer $status)."
echo "Cloudflare takes the key."

printf '%s' "$key" | "$gcloud" secrets versions add cloudflare-ai-key --project your-project-id --data-file=- ||
  stop "Google did not take it."
echo "Stored in Google's Secret Manager as cloudflare-ai-key."
