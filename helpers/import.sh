for PR in 70667 70708 70716; do
     uv run python scripts/import_tasks.py --pr "$PR" &&
     docker build \
         -t "salt-bench:$PR" \
         "tasks/saltstack__salt-$PR/" &&
     uv run python scripts/validate_tasks.py --pr "$PR"
 done

