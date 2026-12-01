export GITHUB_TOKEN="$(gh auth token)"
export GITHUB_TOKENS="$GITHUB_TOKEN"
uv run swebench dataset collect saltstack/salt     --max-pulls 200

