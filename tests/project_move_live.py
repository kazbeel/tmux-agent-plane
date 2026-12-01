#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyte==0.8.2"]
# ///
"""Search and create destinations from both move menus, with native Pi fixtures.

cargo build && uv run tests/project_move_live.py target/debug/tmux-agent-plane
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time

import pyte

SOURCE = Path(__file__).resolve().parents[1]
CLI = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else SOURCE / 'target/debug/tmux-agent-plane'
ROOT = Path(tempfile.mkdtemp(prefix='tap-mv-', dir='/tmp')).resolve()
print('Evidence:', ROOT, flush=True)
TMUX = shutil.which('tmux')
BIN = ROOT / 'bin'
WORK = ROOT / 'project-dir'
for folder in (BIN, WORK, ROOT / 'home', ROOT / 's/tmux-agent-plane/pi'):
    folder.mkdir(parents=True, exist_ok=True)
ENV = dict(os.environ, HOME=str(ROOT / 'home'), XDG_STATE_HOME=str(ROOT / 's'),
           XDG_CONFIG_HOME=str(ROOT / 'config'), CLAUDE_CONFIG_DIR=str(ROOT / 'claude'),
           GROK_HOME=str(ROOT / 'grok'), GROK_LEADER_SOCKET=str(ROOT / 'no.sock'),
           PLANE_NAV_ROOT=str(ROOT), TERM='xterm-256color',
           PATH=str(BIN) + os.pathsep + os.environ['PATH'], TMUX_PANE='%999999')
ENV.pop('TMUX', None)
for identity in ('CODEX_THREAD_ID', 'CODEX_SESSION_ID'):
    ENV.pop(identity, None)
WRAPPER = BIN / 'tmux'
WRAPPER.write_text(f'#!/bin/sh\nexec {TMUX} -S {ROOT / "t"} "$@"\n')
WRAPPER.chmod(0o755)
(BIN / 'tmux-agent-plane').symlink_to(CLI)
for tool in ('osascript', 'notify-send'):
    (BIN / tool).write_text('#!/bin/sh\nexit 0\n')
    (BIN / tool).chmod(0o755)
subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', str(SOURCE / 'tests/fixtures/sidebar/agent.c'),
                '-o', str(BIN / 'pi')], check=True)


def plane(*args):
    p = subprocess.run([str(CLI), *map(str, args)], env=ENV, text=True, capture_output=True, timeout=40)
    assert p.returncode == 0, (args, p.stderr)
    return p.stdout.strip()


def tmux(*args):
    p = subprocess.run([str(WRAPPER), *map(str, args)], env=ENV, text=True, capture_output=True, timeout=10)
    assert p.returncode == 0, (args, p.stderr)
    return p.stdout.strip()


def agents():
    return json.loads(plane('list', '--json'))


class Screen(pyte.Screen):
    def report_device_status(self, mode, **kwargs):
        pass


class Client:
    def __init__(self, session):
        self.screen = Screen(110, 30)
        self.stream = pyte.ByteStream(self.screen)
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 110, 0, 0))
        self.process = subprocess.Popen([str(WRAPPER), 'attach-session', '-t', session], env=ENV,
                                        stdin=self.slave, stdout=self.slave, stderr=self.slave)

    def text(self):
        while select.select([self.master], [], [], 0)[0]:
            self.stream.feed(os.read(self.master, 65536))
        return '\n'.join(self.screen.display)

    def keys(self, value):
        os.write(self.master, value)

    def close(self):
        self.process.kill()
        self.process.wait(timeout=5)
        os.close(self.master)
        os.close(self.slave)


def wait(label, predicate, client, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        client.text()
        time.sleep(.03)
    (ROOT / 'failure.txt').write_text(client.text())
    raise AssertionError((label, ROOT))


def session_names():
    return [s['name'] for s in json.loads(plane('sessions', 'list', '--json'))]


def moved(name, project):
    return next((a for a in agents() if a['name'] == name and a['session'] == project), None)


def type_query(text):
    client.keys(b'\x15' + text.encode())
    wait('typed ' + text, lambda: '› ' + text + '▏' in client.text(), client)


def sidebar_pane():
    rows = tmux('list-panes', '-a', '-F', '#{pane_id} #{window_id} #{@agent-plane-sidebar}').splitlines()
    return next(row.split()[:2] for row in rows if row.endswith(' 1'))


def focus_sidebar():
    pane, window = sidebar_pane()
    client_name = tmux('list-clients', '-F', '#{client_name}')
    tmux('switch-client', '-c', client_name, '-t', pane)
    tmux('select-pane', '-t', pane)
    wait('sidebar focused', lambda: tmux('list-clients', '-F', '#{pane_id}') == pane, client)
    return window


def open_move():
    client.keys(b'v')
    wait('move menu', lambda: 'move hovered to' in client.text() and 'esc cancel' in client.text(), client)


def assert_identity(before, after):
    for field in ('pane', 'process_id', 'session_id', 'completion_epoch', 'name', 'cwd', 'workspace'):
        assert before[field] == after[field], (field, before, after)


SETTINGS = Path.home() / '.gemini/antigravity-cli/settings.json'

def settings_hash():
    return hashlib.sha256(SETTINGS.read_bytes()).hexdigest() if SETTINGS.exists() else None

BASELINE = settings_hash()

STARTED = False
client = None
try:
    tmux('-f', '/dev/null', 'new-session', '-d', '-s', 'harness', '-x', '110', '-y', '30', '/bin/sh')
    tmux('set-option', '-g', 'default-shell', '/bin/sh')
    tmux('set-option', '-g', 'prefix', 'C-a')
    plane('daemon', 'start')
    STARTED = True
    subprocess.run(['bash', str(SOURCE / 'tmux-agent-plane.tmux')], env=ENV, check=True)
    for name in ['source', 'z-destination'] + [f'project-{i:02}' for i in range(20)]:
        plane('sessions', 'create', name, '--cwd', WORK)
    plane('spawn', 'pi', '--in', 'window', '--session', 'source', '--cwd', WORK, '--name', 'hovered')
    before = next(a for a in agents() if a['name'] == 'hovered')
    harness = tmux('display-message', '-p', '-t', '=harness:', '#{window_id}')
    plane('toggle-sidebar', harness)
    client = Client('harness')
    wait('sidebar', lambda: 'c new' in client.text(), client)
    client.keys(b'/hovered\r')
    wait('selected', lambda: 'hovered' in client.text(), client)
    open_move()
    assert 'project-19' not in client.text(), client.text()
    (ROOT / 'move-menu.txt').write_text(client.text())
    assert 'hovered' in client.text() and 'esc cancel' in client.text(), client.text()
    client.keys(b'\x1b[A')
    wait('last destination scrolls into view', lambda: '▌ z-destination' in client.text(), client)
    type_query('z-destination')
    wait('search result', lambda: '▌ z-destination' in client.text(), client)
    client.keys(b'\r')
    wait('existing project move', lambda: moved('hovered', 'z-destination'), client)
    assert_identity(before, moved('hovered', 'z-destination'))
    wait('move menu closed', lambda: 'move hovered to' not in client.text() and 'z-destination' in client.text(), client)
    print('PASS: sidebar scrolls long lists, searches, and moves without restarting', flush=True)

    # A native move can leave the source client in its shell; return to its sidebar.
    focus_sidebar()
    open_move()
    type_query('new-session')
    wait('create row', lambda: '▌ create new-session' in client.text(), client)
    names = session_names()
    client.keys(b'\x03')
    wait('Ctrl-C cancels', lambda: 'move hovered to' not in client.text(), client)
    assert session_names() == names
    open_move()
    type_query('bad.name')
    client.keys(b'\r')
    wait('invalid name refused', lambda: 'session name must' in client.text(), client)
    assert session_names() == names
    type_query('new-session')
    client.keys(b'\r')
    wait('new project move', lambda: moved('hovered', 'new-session'), client)
    assert_identity(before, moved('hovered', 'new-session'))
    shell_cwd = tmux('list-panes', '-t', '=new-session:', '-F', '#{pane_current_path}')
    assert set(shell_cwd.splitlines()) == {str(WORK)}, shell_cwd
    print('PASS: create uses agent cwd/workspace; invalid input and cancellation create nothing', flush=True)

    # Close the sidebar and open the real popup with the plugin binding.
    plane('toggle-sidebar', focus_sidebar())
    client.keys(b'\x01a')
    wait('popup', lambda: 'j/k browse' in client.text(), client)
    open_move()
    type_query('source')
    client.keys(b'\r')
    wait('popup existing move', lambda: moved('hovered', 'source'), client)
    wait('popup move menu closed', lambda: 'move hovered to' not in client.text(), client)
    wait('popup refreshed placement', lambda: any('▌' in row and ' source ' in row for row in client.text().splitlines()), client)
    open_move()
    type_query('popup-project')
    client.keys(b'\r')
    wait('popup new move', lambda: moved('hovered', 'popup-project'), client)
    assert_identity(before, moved('hovered', 'popup-project'))
    print('PASS: popup supports the same search and create flow', flush=True)
    client.keys(b'\x1b')
    wait('popup closed', lambda: 'j/k browse' not in client.text(), client)

    # Final attached sources work from both UIs, carrying the terminal and sidebar.
    plane('spawn', 'pi', '--in', 'session', '--session', 'final-source', '--cwd', WORK, '--name', 'final-agent')
    final_before = next(a for a in agents() if a['name'] == 'final-agent')
    client_name = tmux('list-clients', '-F', '#{client_name}')
    tmux('switch-client', '-c', client_name, '-t', '=final-source:')
    client.keys(b'\x01a')
    wait('final popup', lambda: 'final-agent' in client.text() and 'j/k browse' in client.text(), client)
    client.keys(b'v')
    wait('final move', lambda: 'move final-agent to' in client.text(), client)
    type_query('created-final')
    client.keys(b'\r')
    wait('attached popup create move', lambda: moved('final-agent', 'created-final'), client)
    assert_identity(final_before, moved('final-agent', 'created-final'))
    assert 'final-source' not in session_names()
    assert tmux('list-clients', '-F', '#{session_name}') == 'created-final'
    assert client.process.poll() is None
    client.keys(b'\x1b')
    wait('final popup closed', lambda: 'j/k browse' not in client.text(), client)
    print('PASS: popup creates a destination and keeps the final source terminal attached', flush=True)

    plane('spawn', 'pi', '--in', 'session', '--session', 'sidebar-final', '--cwd', WORK, '--name', 'sidebar-agent')
    sidebar_before = next(a for a in agents() if a['name'] == 'sidebar-agent')
    tmux('switch-client', '-c', client_name, '-t', '=sidebar-final:')
    plane('toggle-sidebar', sidebar_before['window'])
    wait('final sidebar focused', lambda: tmux('list-clients', '-F', '#{@agent-plane-sidebar}') == '1', client)
    own = tmux('list-clients', '-F', '#{pane_id}')
    client.keys(b'/sidebar-agent\r')
    wait('final sidebar selected', lambda: 'sidebar-agent' in client.text(), client)
    client.keys(b'v')
    wait('final sidebar move', lambda: 'move sidebar-agent to' in client.text(), client)
    type_query('created-final')
    client.keys(b'\r')
    wait('attached sidebar existing move', lambda: moved('sidebar-agent', 'created-final'), client)
    assert_identity(sidebar_before, moved('sidebar-agent', 'created-final'))
    assert moved('sidebar-agent', 'created-final')['window'] == sidebar_before['window']
    assert 'sidebar-final' not in session_names()
    assert tmux('list-clients', '-F', '#{session_name} #{pane_id}') == 'created-final ' + own
    wait('carried sidebar usable', lambda: 'move sidebar-agent to' not in client.text() and 'c new' in client.text(), client)
    client.keys(b'v')
    wait('carried sidebar accepts keys', lambda: 'move sidebar-agent to' in client.text(), client)
    client.keys(b'\x03')
    wait('carried sidebar cancels', lambda: 'move sidebar-agent to' not in client.text(), client)
    assert client.process.poll() is None
    print('PASS: sidebar moves the final window, retaining sidebar focus and agent identity', flush=True)
    for log in ROOT.glob('*.input'):
        assert not log.read_bytes().replace(b'\x1b[I', b'').replace(b'\x1b[O', b''), log
    print('PASS: menu keys never reach agent terminals', flush=True)
finally:
    if client:
        client.close()
    if STARTED:
        for a in agents():
            plane('kill', a['name'])
        plane('daemon', 'stop')
    subprocess.run([TMUX, '-S', str(ROOT / 't'), 'kill-server'], env=ENV, capture_output=True)
    assert settings_hash() == BASELINE, 'real Antigravity settings changed'
