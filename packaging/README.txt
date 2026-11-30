Workbench
=========

Runs agent pipelines on your projects, in your browser.

Start it
--------
Windows:      double-click start.bat.
Mac / Linux:  sh start.sh

Workbench opens in your browser. Click Open to pick a project folder
with your file explorer. (Shortcut: drag a project folder onto
start.bat, or run sh start.sh /path/to/project.)

It runs on port 9999. Always open it from the link it prints.
If the port is taken, Workbench is probably already running.

The first start takes a minute while uv fetches Python and the
dependencies. Later starts are quick. Close the window to stop it.

You need
--------
- uv (the start file tells you how to install it if it's missing).
- At least one agent installed and logged in with its own CLI:
  Claude Code (claude), Codex (codex) or GitHub Copilot (copilot).
  Workbench never asks for or stores their credentials.

Where things live
-----------------
Settings and run history: ~/.workbench (set WORKBENCH_HOME to move it).
Pipelines are saved inside each project, e.g. .claude/pipelines/.
