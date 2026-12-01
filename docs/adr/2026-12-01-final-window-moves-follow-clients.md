# Final window moves carry their clients and sidebar

## Decision

Moving the last agent out of a project carries the whole final window, its sidebar and every attached client into the destination. Clients leave the source before it closes and arrive on the moved window with its active pane preserved. This applies to CLI moves and both move menus, for existing and newly created projects.

When other content remains in the source project, only the chosen agent pane moves and clients keep their current views. Linked windows and grouped sessions retain their existing move restrictions.

## Why

An attached terminal is a viewer of the work. It should follow the final window when moving that work empties its project. Keeping the sidebar alive preserves the menu and keyboard focus through the move. Selecting that window in the destination also changes the view for clients already attached there, as tmux sessions share their current window.

## Rejected

- **Refusing every move that empties an attached source.** This blocks ordinary organization from the sidebar and picker.
- **Leaving a new shell in the source.** This creates unrelated content solely to keep an empty project alive.
