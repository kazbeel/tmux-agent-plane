# Turnover

Review every tracked coding agent across all workspaces. Present one plan, then wait for the user to choose which projects to continue. A dedicated agent outside the projects under review makes it easier to leave active work alone.

## Review and propose

Run `python3 <skill directory>/scripts/collect.py` and read the printed digest. It groups agents by project with state, leadership, working directories, recent reports, unsent drafts when visible, and background-shell clues. It saves the agent inventory and pane captures beside the digest. Read individual saved screens or transcripts when the digest leaves a material gap. Use Agent Plane for any fresh agent observation. Keep the review read-only. Avoid sending input, changing leadership, closing panes or sessions, and starting agents during this phase.

Reconcile each project's evidence in time order. Give the latest submitted user decisions precedence and verify consequential claims against local files, Git state, or stored run results. A finished turn can leave unfinished work or a running process. Treat timestamps labeled as state changes as estimates of recency. Quote visible drafts and mark any ambiguous text as unsubmitted.

Present a project-by-project plan with what landed, what's open, the next action and who owns it, and any evidence gaps or decisions the user needs to make. Include complete projects and those already being handled. Link the digest and identify the exact projects where a fresh orchestrator could take over. A complete project, a project waiting solely for user input, or work already owned by an active or blocked agent needs no new orchestrator. Check parent and child links before proposing a handoff. If a dormant orchestrator holds the role, say that the new agent would take it over.

Ask in chat which proposed projects to continue, or whether to continue all of them. End the review turn with the plan and wait for an explicit answer. If there are no eligible projects, the plan is the deliverable.

## Continue approved projects

1. Recheck each selected project with `tmux-agent-plane sessions list --json` and `tmux-agent-plane list --json` before acting. Check linked agents, changes since the review, existing leadership, and active work. If the plan is stale or the project has disappeared, report the change and skip that project.
2. Write one self-contained handoff per approved project. Include the goal and completion criteria, exact worktree and relevant paths or commits, the next action, decisions and limits, unfinished verification, and pointers to the saved evidence. Preserve unsubmitted drafts as context, with their status clearly marked. Give the orchestrator only the work the user approved.
3. Start one named orchestrator per project in its existing tmux session. Use Claude unless the user requests another kind, and honor the Agent Plane spawn preferences. Let each orchestrator work independently after launch.

   ```bash
   tmux-agent-plane spawn claude "$(cat "$handoff_file")" --in window --session "$session_id" --cwd "$project_dir" --name "$agent_name" &&
     tmux-agent-plane orchestrator set "$agent_name"
   ```

4. Verify the launched agents, project locations and leadership with `list --json`. Report who took over and any projects skipped or launch failures. If a launch fails, check the reported pane and inventory before considering another launch so work starts only once. Existing conversations stay available as handoff evidence.
