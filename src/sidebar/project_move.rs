//! `v`: search existing projects or type a new session name, in either agent list.

use super::{Sidebar, cancels, delete_word};
use crate::index::{Agent, State, WorkspaceSession};
use crate::ui::{SUBTEXT, TEXT, colour, hints, truncate};
use crate::{sessions, tasks};
use nucleo_matcher::pattern::{AtomKind, CaseMatching, Normalization, Pattern};
use nucleo_matcher::{Matcher, Utf32Str};
use ratatui::crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use ratatui::style::Style;
use ratatui::text::Line;

pub(crate) struct ProjectMove {
    /// The agent when `v` was pressed; moves revalidate its native identity.
    agent: Agent,
    projects: Vec<WorkspaceSession>,
    /// Names in every workspace: tmux names are global, so these cannot be created.
    taken: Vec<String>,
    query: String,
    matches: Vec<usize>,
    selected: usize,
    error: Option<String>,
}

impl ProjectMove {
    fn can_create(&self) -> bool {
        !self.query.is_empty() && !self.taken.contains(&self.query)
    }

    fn count(&self) -> usize {
        self.matches.len() + usize::from(self.can_create())
    }

    fn search(&mut self) {
        let pattern = Pattern::new(
            &self.query,
            CaseMatching::Ignore,
            Normalization::Never,
            AtomKind::Fuzzy,
        );
        let mut matcher = Matcher::new(nucleo_matcher::Config::DEFAULT);
        let mut buffer = Vec::new();
        let mut matches: Vec<_> = self
            .projects
            .iter()
            .enumerate()
            .filter_map(|(i, project)| {
                pattern
                    .score(Utf32Str::new(&project.name, &mut buffer), &mut matcher)
                    .map(|score| (i, score))
            })
            .collect();
        matches.sort_by_key(|(_, score)| std::cmp::Reverse(*score));
        self.matches = matches.into_iter().map(|(i, _)| i).collect();
        self.selected = 0;
    }

    fn step(&mut self, down: bool) {
        let count = self.count();
        if count > 0 {
            self.selected = (self.selected + if down { 1 } else { count - 1 }) % count;
        }
    }
}

impl Sidebar {
    /// While a destination is typed, every key belongs to this menu.
    pub(crate) fn move_key(&mut self, key: KeyEvent) -> bool {
        if let Some(picker) = &mut self.project_move {
            picker.error = None;
            let ctrl = key.modifiers.contains(KeyModifiers::CONTROL);
            match key.code {
                _ if cancels(key) => self.project_move = None,
                KeyCode::Down => picker.step(true),
                KeyCode::Up => picker.step(false),
                KeyCode::Char('j') if ctrl => picker.step(true),
                KeyCode::Char('k') if ctrl => picker.step(false),
                KeyCode::Enter if picker.count() > 0 => {
                    let (name, result) = if let Some(&i) = picker.matches.get(picker.selected) {
                        let project = &picker.projects[i];
                        (
                            project.name.clone(),
                            sessions::move_agent(&picker.agent, &project.id),
                        )
                    } else {
                        (
                            picker.query.clone(),
                            sessions::move_to_new_project(&picker.agent, &picker.query),
                        )
                    };
                    match result {
                        Ok(_) => {
                            self.notice = Some(format!("moved {} to {name}", picker.agent.name));
                            self.project_move = None;
                        }
                        Err(error) => picker.error = Some(format!("{error:#}")),
                    }
                }
                KeyCode::Backspace => {
                    picker.query.pop();
                    picker.search();
                }
                KeyCode::Char('w') if ctrl => {
                    delete_word(&mut picker.query);
                    picker.search();
                }
                KeyCode::Char('u') if ctrl => {
                    picker.query.clear();
                    picker.search();
                }
                KeyCode::Char(c) if !ctrl => {
                    picker.query.push(c);
                    picker.search();
                }
                _ => {}
            }
            return true;
        }
        if key.code != KeyCode::Char('v')
            || !key.modifiers.is_empty()
            || self.editing.is_some()
            || self.typing_query()
            || self.auto_name.open
            || self.help.open
            || self.killing.is_some()
            || self.new_agent.is_some()
            || self.project_rename.is_some()
            || self.tasks.stopping.is_some()
            || self.restore.is_open()
            || self.menu.is_open()
        {
            return false;
        }
        self.notice = None;
        let Some(agent) = self.selected() else {
            self.notice = Some("select an agent to move it".into());
            return true;
        };
        let projects: Vec<_> = self
            .workspaces
            .iter()
            .filter(|w| w.name == agent.workspace)
            .flat_map(|w| &w.sessions)
            .filter(|s| s.name != agent.session && s.name != tasks::SESSION)
            .cloned()
            .collect();
        let mut picker = ProjectMove {
            agent: agent.clone(),
            taken: self
                .workspaces
                .iter()
                .flat_map(|w| &w.sessions)
                .map(|s| s.name.clone())
                .chain([tasks::SESSION.into()])
                .collect(),
            projects,
            query: String::new(),
            matches: Vec::new(),
            selected: 0,
            error: None,
        };
        picker.search();
        self.project_move = Some(picker);
        true
    }
}

pub(crate) fn footer(picker: &ProjectMove, width: usize, height: usize) -> Vec<Line<'static>> {
    // Keep the destination under the selection visible, without swallowing the agent list.
    let rows = height
        .saturating_sub(3 + usize::from(picker.error.is_some()))
        .clamp(1, 6);
    let start = picker.selected.saturating_sub(rows - 1);
    let end = (start + rows).min(picker.count());
    let mut lines = vec![
        Line::styled(
            truncate(
                &format!(
                    " move {} to{}{}",
                    picker.agent.name,
                    if start > 0 { " ↑" } else { "" },
                    if end < picker.count() { " ↓" } else { "" }
                ),
                width,
            ),
            Style::default().fg(TEXT).bold(),
        ),
        Line::styled(
            format!(
                " › {}▏",
                picker
                    .query
                    .chars()
                    .rev()
                    .take(width.saturating_sub(5))
                    .collect::<Vec<_>>()
                    .into_iter()
                    .rev()
                    .collect::<String>()
            ),
            Style::default().fg(TEXT),
        ),
    ];
    if picker.query.is_empty() {
        lines[1] = Line::styled(" › ▏ search or new session", SUBTEXT);
    }
    if picker.count() == 0 {
        lines.push(Line::styled(" type a new session name", SUBTEXT));
    }
    for row in start..end {
        let name = match picker.matches.get(row) {
            Some(&i) => picker.projects[i].name.clone(),
            None => format!("create {}", picker.query),
        };
        lines.push(Line::styled(
            truncate(
                &format!(" {} {name}", if row == picker.selected { "▌" } else { " " }),
                width,
            ),
            if row == picker.selected {
                Style::default().fg(TEXT).bold()
            } else {
                Style::default().fg(SUBTEXT)
            },
        ));
    }
    if let Some(error) = &picker.error {
        lines.push(Line::styled(
            truncate(&format!(" {error}"), width),
            colour(State::Blocked),
        ));
    }
    lines.push(hints(&[("↑↓", "choose"), ("⏎", "move"), ("esc", "cancel")]));
    lines
}

#[cfg(test)]
mod tests {
    use super::super::Origin;
    use super::super::tests::showing;
    use super::*;
    use crate::index::{Kind, Workspace, WorkspaceSession};
    use ratatui::crossterm::event::KeyModifiers;

    fn agent() -> Agent {
        Agent {
            name: "lead".into(),
            pane: "%1".into(),
            kind: Kind::Claude,
            state: State::Idle,
            detail: None,
            title: String::new(),
            location: "csj:1.0".into(),
            session: "csj".into(),
            workspace: "main".into(),
            window: "@1".into(),
            cwd: "/tmp".into(),
            parent: None,
            parent_ended: false,
            orchestrator: false,
            process_id: 0,
            session_id: None,
            state_since: 0,
            completions: 0,
            reported_completions: None,
            completion_epoch: None,
            project_slot: None,
            visible: false,
        }
    }

    fn workspace(name: &str, sessions: &[&str]) -> Workspace {
        Workspace {
            name: name.into(),
            sessions: sessions
                .iter()
                .enumerate()
                .map(|(i, s)| WorkspaceSession {
                    id: format!("${i}"),
                    name: (*s).into(),
                })
                .collect(),
        }
    }

    fn press(sidebar: &mut Sidebar, key: KeyEvent) -> bool {
        sidebar.action_key(key, Origin::Popup("client"))
    }

    fn footer_text(sidebar: &Sidebar) -> Vec<String> {
        footer(sidebar.project_move.as_ref().unwrap(), 38, 12)
            .iter()
            .map(Line::to_string)
            .collect()
    }

    fn ctrl(c: char) -> KeyEvent {
        KeyEvent::new(KeyCode::Char(c), KeyModifiers::CONTROL)
    }

    fn type_text(sidebar: &mut Sidebar, text: &str) {
        for c in text.chars() {
            assert!(press(sidebar, KeyEvent::from(KeyCode::Char(c))));
        }
    }

    #[test]
    fn v_scopes_destinations_and_arrows_wrap() {
        let mut sidebar = showing(vec![agent()]);
        sidebar.workspaces = vec![
            workspace("main", &["csj", "site", tasks::SESSION, "api"]),
            workspace("other", &["far"]),
        ];
        press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        assert_eq!(
            footer_text(&sidebar),
            [
                " move lead to",
                " › ▏ search or new session",
                " ▌ site",
                "   api",
                " ↑↓ choose  ⏎ move  esc cancel "
            ]
        );
        press(&mut sidebar, KeyEvent::from(KeyCode::Up));
        assert_eq!(footer_text(&sidebar)[3], " ▌ api");
        press(&mut sidebar, ctrl('j'));
        assert_eq!(footer_text(&sidebar)[2], " ▌ site");
        press(&mut sidebar, KeyEvent::from(KeyCode::Down));
        press(&mut sidebar, ctrl('k'));
        assert_eq!(footer_text(&sidebar)[2], " ▌ site");
        for cancel in [KeyEvent::from(KeyCode::Esc), ctrl('c')] {
            press(&mut sidebar, cancel);
            assert!(sidebar.project_move.is_none());
            assert!(!sidebar.left);
            press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        }
    }

    #[test]
    fn typing_searches_fuzzily_and_shortcuts_are_text() {
        let mut sidebar = showing(vec![agent()]);
        sidebar.workspaces = vec![workspace("main", &["csj", "API-service", "site"])];
        press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        type_text(&mut sidebar, "apS");
        assert_eq!(footer_text(&sidebar)[2], " ▌ API-service");
        press(&mut sidebar, ctrl('u'));
        type_text(&mut sidebar, "cqwxjk?日本");
        assert!(
            sidebar.new_agent.is_none()
                && sidebar.killing.is_none()
                && !sidebar.menu.is_open()
                && !sidebar.help.open
        );
        assert!(!sidebar.left);
        assert_eq!(sidebar.project_move.as_ref().unwrap().query, "cqwxjk?日本");
        press(&mut sidebar, KeyEvent::from(KeyCode::Backspace));
        assert_eq!(sidebar.project_move.as_ref().unwrap().query, "cqwxjk?日");
        press(&mut sidebar, ctrl('u'));
        type_text(&mut sidebar, "new project");
        press(&mut sidebar, ctrl('w'));
        assert_eq!(sidebar.project_move.as_ref().unwrap().query, "new ");
    }

    #[test]
    fn new_session_is_an_explicit_row_and_global_names_are_reserved() {
        let mut sidebar = showing(vec![agent()]);
        sidebar.workspaces = vec![
            workspace("main", &["csj", "api"]),
            workspace("other", &["far"]),
        ];
        press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        type_text(&mut sidebar, "ap");
        assert_eq!(footer_text(&sidebar)[2..4], [" ▌ api", "   create ap"]);
        press(&mut sidebar, KeyEvent::from(KeyCode::Down));
        assert_eq!(footer_text(&sidebar)[3], " ▌ create ap");
        for taken in ["api", "csj", "far", tasks::SESSION] {
            press(&mut sidebar, ctrl('u'));
            type_text(&mut sidebar, taken);
            assert!(!sidebar.project_move.as_ref().unwrap().can_create());
        }
        press(&mut sidebar, ctrl('u'));
        type_text(&mut sidebar, "new-project");
        assert_eq!(footer_text(&sidebar)[2], " ▌ create new-project");
        press(&mut sidebar, ctrl('u'));
        type_text(&mut sidebar, "bad.name");
        press(&mut sidebar, KeyEvent::from(KeyCode::Enter));
        assert!(
            sidebar
                .project_move
                .as_ref()
                .unwrap()
                .error
                .as_deref()
                .unwrap()
                .contains("session name")
        );
    }

    #[test]
    fn v_opens_with_no_destinations_and_empty_navigation_is_safe() {
        let mut sidebar = showing(Vec::new());
        press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        assert_eq!(
            sidebar.notice.as_deref(),
            Some("select an agent to move it")
        );
        let mut sidebar = showing(vec![agent()]);
        sidebar.workspaces = vec![workspace("main", &["csj"])];
        press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        for code in [KeyCode::Up, KeyCode::Down, KeyCode::Enter] {
            press(&mut sidebar, KeyEvent::from(code));
        }
        assert!(sidebar.project_move.is_some());
        type_text(&mut sidebar, "new-project");
        assert_eq!(footer_text(&sidebar)[2], " ▌ create new-project");
    }

    #[test]
    fn long_lists_scroll_inside_the_height_budget_and_keep_selection_visible() {
        let mut sidebar = showing(vec![agent()]);
        let names: Vec<_> = (0..30).map(|i| format!("project-{i:02}")).collect();
        sidebar.workspaces = vec![workspace(
            "main",
            &names.iter().map(String::as_str).collect::<Vec<_>>(),
        )];
        press(&mut sidebar, KeyEvent::from(KeyCode::Char('v')));
        for height in [4, 6, 12] {
            for _ in 0..30 {
                press(&mut sidebar, KeyEvent::from(KeyCode::Down));
                let picker = sidebar.project_move.as_ref().unwrap();
                let lines = footer(picker, 38, height);
                assert!(lines.len() <= height.min(9));
                assert!(
                    lines.iter().any(
                        |line| line.to_string() == format!(" ▌ project-{:02}", picker.selected)
                    )
                );
            }
        }
    }
}
