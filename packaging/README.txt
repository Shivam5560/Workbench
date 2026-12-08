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

It runs at http://127.0.0.1:9999 (bookmark it).
If the port is taken, Workbench is probably already running.

The first start installs what is missing and takes a minute or two:
uv (a small Python launcher), Python 3.12 if needed, and Workbench.
Later starts install nothing and open in seconds. A newer release
installs itself once, the first time you start it.
Close the window (or press Ctrl+C) to stop Workbench.

You need
--------
- An internet connection for the first start.
- At least one agent installed and logged in with its own CLI:
  Claude Code (claude), Codex (codex) or GitHub Copilot (copilot).
  Workbench never asks for or stores their credentials.

Where things live
-----------------
Settings and run history: ~/.workbench (set WORKBENCH_HOME to move it).
Pipelines are saved inside each project, e.g. .claude/pipelines/.
