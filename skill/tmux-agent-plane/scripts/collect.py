#!/usr/bin/env python3
"""Read-only inventories for the Agent Plane skill.

    collect.py         write a turnover digest, agent records, and screens
    collect.py clean   inspect detached sessions without tracked agents
"""
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SESSION_IDLE_HOURS = 2
SHELLS = {"zsh", "bash", "sh", "fish"}
SCREEN_LINES = 150
FINAL_REPORT_CHARS = 4000
EARLIER_REPORT_CHARS = 800
USER_MESSAGE_CHARS = 400
SCREEN_TAIL_LINES = 60


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def plane(*args):
    result = run("tmux-agent-plane", *args)
    if result.returncode != 0:
        raise RuntimeError(f"tmux-agent-plane {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def fmt_age(seconds):
    minutes = max(0, int(seconds)) // 60
    return f"{minutes // 60}h{minutes % 60:02d}m"


def parse_draft(kind, screen):
    """Return text typed into the agent's prompt but not submitted, or None when empty."""
    lines = screen.rstrip("\n").split("\n")
    if kind == "claude":
        rules = [i for i, line in enumerate(lines) if re.match(r"^\s*─{5,}\s*$", line)]
        if len(rules) < 2:
            raise ValueError("no Claude prompt box on screen")
        box = lines[rules[-2] + 1 : rules[-1]]
        text = "\n".join(line.strip() for line in box).strip()
        text = re.sub(r"^❯\s*", "", text)
    elif kind == "codex":
        starts = [i for i, line in enumerate(lines) if line.startswith("›")]
        if not starts:
            raise ValueError("no Codex prompt on screen")
        box = []
        for line in lines[starts[-1] :]:
            if not line.strip():
                break
            box.append(line.strip())
        text = "\n".join(box).removeprefix("›").strip()
        if text == "Ask Codex to do anything":
            return None
    else:
        raise ValueError(f"no prompt parser for {kind}")
    return text or None


def live_shells(screen):
    tail = "\n".join(screen.rstrip("\n").split("\n")[-6:])
    match = re.search(r"(\d+) shells?\b", tail)
    return int(match.group(1)) if match else 0


def message_text(message):
    content = message.get("content", "")
    if isinstance(content, str):
        return content.strip()
    parts = [p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"]
    return "\n".join(parts).strip()


def read_transcript(session_id):
    """Return the transcript path, last assistant time, assistant texts and user texts."""
    paths = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{session_id}.jsonl"))
    if len(paths) != 1:
        raise ValueError(f"expected one transcript for {session_id}, found {len(paths)}")
    last_time, assistant, users = None, [], []
    with open(paths[0], errors="replace") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("isSidechain") or entry.get("isMeta"):
                continue
            kind = entry.get("type")
            if kind == "assistant":
                last_time = dt.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
                text = message_text(entry.get("message", {}))
                if text:
                    assistant.append(text)
            elif kind == "user":
                text = message_text(entry.get("message", {}))
                skip = text.startswith(("<", "[Request", "Base directory for this skill"))
                if text and not skip and (not users or users[-1] != text):
                    users.append(text)
    return paths[0], last_time, assistant, users


def inspect(agent, out, now):
    kind = agent["kind"]
    info = {"problems": [], "draft": None, "shells": 0, "users": [], "reports": [], "transcript": None}
    info["finished"] = dt.datetime.fromtimestamp(agent["state_since"] / 1000).astimezone()
    info["time_source"] = "last state change"
    screen_path = out / "screens" / f"{agent['pane']}.txt"
    screen = ""
    try:
        screen = plane("read", agent["pane"], "--lines", str(SCREEN_LINES))
        screen_path.write_text(screen)
        info["screen_path"] = screen_path
        info["shells"] = live_shells(screen)
        if agent["state"] in ("idle", "done"):
            info["draft"] = parse_draft(kind, screen)
    except (RuntimeError, ValueError) as error:
        info["problems"].append(str(error))
    if kind == "claude" and agent["session_id"]:
        try:
            path, last_time, assistant, users = read_transcript(agent["session_id"])
            info["transcript"] = path
            info["users"] = users[-2:]
            if last_time:
                info["finished"] = last_time.astimezone()
                info["time_source"] = "last Claude assistant entry"
            if assistant:
                earlier = [t for t in assistant[:-1] if len(t) > 200][-2:]
                info["reports"] = [t[:EARLIER_REPORT_CHARS] for t in earlier]
                info["reports"].append(assistant[-1][:FINAL_REPORT_CHARS])
        except (OSError, ValueError) as error:
            info["problems"].append(str(error))
    if not info["reports"] and screen:
        kept = []
        for line in screen.split("\n"):
            if line.strip() and (not kept or kept[-1] != line):
                kept.append(line)
        info["reports"] = ["\n".join(kept[-SCREEN_TAIL_LINES:])]
        stamps = re.findall(r"(?:done|•)\s+(\d{1,2}:\d{2} [AP]M)", screen)
        if stamps:
            info["screen_time"] = stamps[-1]
    info["quiet"] = (now - info["finished"]).total_seconds()
    return info


def git_state(path):
    head = run("git", "-C", path, "log", "-1", "--format=%h %ci %s")
    if head.returncode != 0:
        return "not a git repository"
    branch = run("git", "-C", path, "branch", "--show-current").stdout.strip()
    dirty = run("git", "-C", path, "status", "--short").stdout.splitlines()
    ahead = run("git", "-C", path, "rev-list", "--count", "@{u}..HEAD")
    unpushed = ahead.stdout.strip() if ahead.returncode == 0 else "no upstream"
    return f"{branch} {head.stdout.strip()[:80]} | uncommitted: {len(dirty)} | unpushed: {unpushed}"


def listening_ports():
    result = run("lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn")
    if result.returncode and (result.returncode != 1 or result.stderr):
        raise RuntimeError(f"lsof: {result.stderr.strip() or result.returncode}")
    ports, pid = {}, None
    for line in result.stdout.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n"):
            ports.setdefault(pid, set()).add(line[1:].rsplit(":", 1)[-1])
    return ports


def is_shell(command):
    return os.path.basename(command.split()[0]).lstrip("-") in SHELLS


def pane_processes(pane_pid, commands, children):
    """Return what is running in a pane: its own process unless a shell, and all descendants."""
    found = [] if is_shell(commands[pane_pid]) else [pane_pid]
    stack = list(children.get(pane_pid, []))
    while stack:
        pid = stack.pop()
        found.append(pid)
        stack.extend(children.get(pid, []))
    return found


def session_proposal(idle_seconds, panes):
    """Apply the skill's session rules. The user makes the final call."""
    if idle_seconds < SESSION_IDLE_HOURS * 3600:
        return f"LEAVE (active under {SESSION_IDLE_HOURS} hours ago)"
    running = [process for pane in panes for process in pane["processes"]]
    if not running:
        return "CLOSE? (idle shells only)"
    return f"ASK (running: {'; '.join(running)})"


def print_sessions():
    now = dt.datetime.now().astimezone().timestamp()
    sessions = [
        session for session in json.loads(plane("sessions", "list", "--json"))
        if not session["agents"] and not session["attached"]
    ]
    if not sessions:
        print("No detached sessions without tracked agents.")
        return
    table = run("ps", "-axo", "pid=,ppid=,command=")
    if table.returncode != 0:
        raise RuntimeError(f"ps: {table.stderr.strip()}")
    commands, children = {}, {}
    for line in table.stdout.splitlines():
        pid, ppid, command = line.split(None, 2)
        commands[pid] = command
        children.setdefault(ppid, []).append(pid)
    ports_by_pid = listening_ports()
    pane_format = "#{session_activity}\x1f#{pane_pid}\x1f#{@agent-plane-sidebar}\x1f#{pane_current_path}"
    for session in sessions:
        session_id = session["id"]
        listed = run("tmux", "list-panes", "-s", "-t", session_id, "-F", pane_format)
        if listed.returncode or not listed.stdout:
            raise RuntimeError(f"tmux list-panes for {session_id}: {listed.stderr.strip() or 'no panes'}")
        panes, activity = [], []
        for line in listed.stdout.splitlines():
            seen, pane_pid, sidebar, cwd = line.split("\x1f", 3)
            activity.append(int(seen))
            if sidebar == "1":
                continue
            if pane_pid not in commands:
                raise RuntimeError(f"pane process {pane_pid} in {session_id} changed during inspection")
            processes = []
            for pid in pane_processes(pane_pid, commands, children):
                ports = ",".join(sorted(ports_by_pid.get(pid, [])))
                details = f" ports={ports}" if ports else ""
                processes.append(f"{commands[pid][:100]}{details} (pid {pid})")
            panes.append({"cwd": cwd, "processes": processes})
        idle = now - max(activity)
        cwds = ", ".join(sorted({pane["cwd"] for pane in panes}))
        print(f"{session['name']} ({session_id}) | idle {fmt_age(idle)} | {len(session['windows'])} windows | {cwds}")
        print(f"  {session_proposal(idle, panes)}")


def digest(agents, infos, out, now):
    lines = [f"# Turnover digest, {now:%Y-%m-%d %H:%M %Z}", f"Evidence: {out}", ""]
    for session in sorted({a["session"] for a in agents}):
        members = sorted(
            (a for a in agents if a["session"] == session),
            key=lambda a: infos[a["name"]]["finished"],
        )
        lines.append(f"## Project {session} ({members[0]['workspace']})")
        for path in sorted({a["cwd"] for a in members}):
            lines.append(f"- git {path}: {git_state(path)}")
        lines.append("")
        for agent in members:
            info = infos[agent["name"]]
            name = agent["name"]
            finished = f"{info['finished']:%m-%d %H:%M} ({info['time_source']})"
            parent = next((a["name"] for a in agents if a["pane"] == agent["parent"]), agent["parent"])
            role = " (orchestrator)" if agent["orchestrator"] else ""
            lines.append(f"### {name}{role}")
            lines.append(
                f"{agent['kind']} {agent['state']} | {finished}, {fmt_age(info['quiet'])} ago"
                f" | turns {agent['completions']} | parent {parent} | {agent['cwd']} | task: {agent['title']}"
            )
            if agent["detail"]:
                lines.append(f"State detail: {agent['detail']}")
            if agent["self"]:
                lines.append("This agent is running the review.")
            if "screen_time" in info:
                lines.append(f"Screen shows last finish at {info['screen_time']}.")
            if info["draft"]:
                lines.extend([f"**UNSENT DRAFT:** {info['draft']}", ""])
            if info["shells"]:
                lines.append(f"**LIVE BACKGROUND SHELLS: {info['shells']}.** The agent may still be waiting on them, or they may be hung.")
            for problem in info["problems"]:
                lines.append(f"**CHECK BY HAND:** {problem}")
            if "screen_path" in info:
                lines.append(f"Screen: {info['screen_path']}")
            if info["transcript"]:
                lines.append(f"Transcript: {info['transcript']}")
            for text in info["users"]:
                lines.append(f"> User or relay: {text[:USER_MESSAGE_CHARS]}")
            for text in info["reports"]:
                lines.extend(["", text])
            lines.append("")
    return "\n".join(lines)


def main():
    if sys.argv[1:] == ["clean"]:
        print_sessions()
        return
    if sys.argv[1:]:
        sys.exit(__doc__)
    now = dt.datetime.now().astimezone()
    state = Path(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")))
    agents = json.loads(plane("list", "--json"))
    root = state / "tmux-agent-plane" / "turnover"
    root.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=f"{now:%Y-%m-%dT%H%M%S}-", dir=root))
    (out / "screens").mkdir()
    (out / "agents.json").write_text(json.dumps(agents, indent=2))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda agent: inspect(agent, out, now), agents)
        infos = {agent["name"]: info for agent, info in zip(agents, results)}
    (out / "digest.md").write_text(digest(agents, infos, out, now))
    print(out / "digest.md")
    for agent in sorted(agents, key=lambda a: (a["session"], infos[a["name"]]["finished"])):
        info = infos[agent["name"]]
        flags = []
        if info["draft"]:
            flags.append("DRAFT")
        if info["shells"]:
            flags.append(f"SHELLS={info['shells']}")
        if info["problems"]:
            flags.append("CHECK")
        print(
            f"{agent['session']:14} {agent['name']:20} {agent['state']:8} "
            f"{fmt_age(info['quiet']):>7} ago  {' '.join(flags)}"
        )


if __name__ == "__main__":
    main()
