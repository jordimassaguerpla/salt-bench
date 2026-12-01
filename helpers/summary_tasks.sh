jq -r '[
   .instance_id,
   (.problem_statement | split("\n")[0])
 ] | @tsv' tasks/salt-task-instances.jsonl


