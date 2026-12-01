watch -n 5 -d "jq -s '{
  total: length,
  merged: (map(select(.merged_at != null)) | length),
  with_resolved_issues: (
    map(select((.resolved_issues | length) > 0)) | length
  )
}' prs/salt-prs.jsonl"
