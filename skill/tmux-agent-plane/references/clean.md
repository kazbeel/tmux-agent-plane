# Session cleanup

Inventory detached tmux sessions with no tracked agents. Open with `python3 <skill directory>/scripts/collect.py clean`. It prints exact session names and IDs, activity and directory information, and running processes with any listening ports. Cleanup covers sessions across workspaces.

- `CLOSE?` marks sessions idle for at least two hours that hold only idle shells. Recommend these for closure.
- `ASK` marks idle sessions with running processes. Give the process details and say that closing the session can stop them.
- `LEAVE` marks sessions active within the last two hours. Leave them open.

Present the proposed closures and ask in chat which exact sessions to close. For selected sessions, rerun the inventory immediately before closing them. Skip any session missing from the refreshed candidates, with a different ID, recent activity, or changed contents. Ask again if newly discovered processes change the consequences.

Close each confirmed detached, agentless session by the verified ID. The tmux condition rechecks attachment at execution time.

```bash
tmux if-shell -F -t "$session_id" '#{==:#{session_attached},0}' "kill-session -t $session_id"
```

Verify closures with `tmux-agent-plane sessions list --json`. Report which closed and any selected sessions kept because their state changed.
