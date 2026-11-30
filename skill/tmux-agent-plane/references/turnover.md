# Turnover

The turnover caller is a coordinator across projects. Review every tracked coding agent across all workspaces, present one plan, and wait for the user to choose which projects to continue. After approval, hand the work to Agent Plane workers: give each a scoped handoff, track and verify the outcome, and report decisions and blockers. Workers do the project work and any cleanup. Never implement, run or watch builds, deploys or merges, or clean up personally. A designated project orchestrator coordinates its own project's work. A dedicated agent outside the projects under review makes it easier to leave active work alone.

## Review and propose

Run `python3 <skill directory>/scripts/collect.py` and read the printed digest. It groups agents by project with state, leadership, working directories, recent reports, unsent drafts when visible, and background-shell clues. It saves the agent inventory and pane captures beside the digest. Read individual saved screens or transcripts when the digest leaves a material gap. Use Agent Plane for any fresh agent observation. Keep the review read-only. Avoid sending input, changing leadership, closing panes or sessions, and starting agents during this phase.

Reconcile each project's evidence in time order. Give the latest submitted user decisions precedence and verify consequential claims against local files, Git state, or stored run results. A finished turn can leave unfinished work or a running process. Treat timestamps labeled as state changes as estimates of recency. Quote visible drafts and mark any ambiguous text as unsubmitted.

Append the full reconciliation to the digest under `## Review`, one section per project: what landed, what's open, the next action and who owns it, evidence with paths, exact handoff details, and gaps. This file is the only write in the review phase. A complete project, a project waiting solely for user input, or work already owned by an active or blocked agent needs no new lead. Check parent and child links before proposing a handoff. If a dormant orchestrator holds the role, note that the new lead takes it over.

Also propose cleanup. Run `python3 <skill directory>/scripts/collect.py clean` and `tmux-agent-plane task list --json`. Candidates are finished agents whose work has landed or been handed off, sessions the inventory marks `CLOSE?`, and background tasks no live agent or incoming lead needs. Name each one exactly, with session IDs. Keep anything working, blocked, holding an unsent draft or live shell, still awaiting a user check, or needed by an incoming lead, and record the reason in the digest.

Reply with one short fenced text block, one line per relevant project and a `CLEANUP` section, then the choice and the digest path. Keep the lines terse; evidence and detail stay in the digest. Add a user decision only when one materially changes the plan.

```text
READY FOR A NEW LEAD
  website          --> Reconcile live rollout with main
  course slides    --> Align Lesson 6 slides and notes

ALREADY COVERED
  video edit       --> Transcribing. Editor brings lesson map.
  HQ               --> Live. iPhone check needs Alex.

CLEANUP
  agents (6)       --> site-lead, slide-review, codex-332, ...
  sessions (2)     --> notes ($8), tracker ($7)
  tasks (4)        --> hq-web, hq-dev, site-preview, hq-postgres
```

Which should I hand off, website, course slides, or both? And should I run the cleanup?

[Full digest](<digest path>)

End the review turn there and wait for an explicit answer. If there are no eligible projects, the block is the deliverable.

## Continue approved projects

1. Recheck each selected project with `tmux-agent-plane sessions list --json` and `tmux-agent-plane list --json` before acting. Check linked agents, changes since the review, existing leadership, and active work. Address agents by their current Agent Plane names and pane IDs. If the plan is stale or the project has disappeared, report the change and skip that project.
2. Write one self-contained handoff per approved project. Include the goal and completion criteria, exact worktree and relevant paths or commits, the next action, decisions and limits, unfinished verification, and pointers to the digest's `## Review` section and saved evidence. Preserve unsubmitted drafts as context, with their status clearly marked. Give the worker only the work the user approved.
3. Start one named orchestrator per project in its existing tmux session. Use Claude unless the user requests another kind, and honor the Agent Plane spawn preferences. Let each orchestrator work independently after launch.

   ```bash
   tmux-agent-plane spawn claude "$(cat "$handoff_file")" --in window --session "$session_id" --cwd "$project_dir" --name "$agent_name" &&
     tmux-agent-plane orchestrator set "$agent_name"
   ```

4. Verify the launched agents, project locations and leadership with `list --json`. If a launch fails, check the reported pane and inventory before considering another launch so work starts only once. Existing conversations stay available as handoff evidence.
5. Track outcomes with `wait` and `read`, verify each reported result against Git state or stored run results, and report who took over, decisions and blockers, skipped projects and launch failures. Answer workers' questions only within what the user approved; take anything wider back to the user.

## Cleanup during turnover

Cleanup runs only on the user's approval of the proposed `CLEANUP` list or a separate cleanup request. Approval covers exactly the listed items. As soon as the incoming owners are working, delegate it to one named cleanup worker. Hand it the approved names and session IDs, the agents to keep with their reasons, and the reason each item is independent. The worker:

1. Rechecks each agent with `list --json` and `read` immediately before closing it. A candidate must be idle or done, with an empty input box and no running background subagent or shell. Verify a claimed landing, such as a pushed commit, against Git. Close it with `kill`.
2. Follows [Session cleanup](clean.md) for sessions, closing only those that still match by ID and remain idle and detached.
3. Searches the kept agents' recent screens for the tasks' names and ports before stopping anything. Stops dev clients before the databases they use, then removes exited task entries with `task stop`. Once `task list` is empty, confirms the ports are closed and no process from a task command remains. A database server can survive its closed pane. Stop it cleanly with its own tool, such as `pg_ctl stop -m fast`, for an approved task.
4. Skips any item that changed, and reports exact closed names and counts, kept items with reasons, the final `list`, `sessions list` and `task list` inventory, and leftovers outside the approval.

Judge each item separately. Hold back only an item with a real dependency or an unapproved destructive consequence, such as a background process the incoming owner still needs, a live editor, a blocked agent, or an unsent draft. Ask the user about those. Work still running in one project never delays cleanup of an unrelated item; a long merge or deploy holds back only the items it depends on.
