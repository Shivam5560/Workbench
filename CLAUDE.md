# Workbench

Local tool that runs agent pipelines (YAML) on projects, with a web UI. Python backend (`src/workbench`, FastAPI + LangGraph), React web app (`web/`). User docs are in `README.md`.

## Checks

- Backend: `uv run pytest -q`
- Web: `cd web && npx tsc --noEmit -p . && npx vitest run`
- Build the web app into the package: `npm --prefix web run build` (writes `src/workbench/static/`, which is git-ignored)
- Try it without agent costs: `WORKBENCH_FAKE=1 uv run workbench --no-browser --port 9988`, then open http://127.0.0.1:9988/

## Release

1. Raise `version` in `pyproject.toml`, then run `uv lock` so `uv.lock` matches. Merge to `main`.
2. Tag and push: `git tag v0.4.0 && git push origin v0.4.0`
3. `.github/workflows/release.yml` does the rest:
   - Runs both test suites and sets the version from the tag.
   - Builds `workbench-<version>.zip`: the wheel, `start.bat`, `start.sh` and `README.txt` (`packaging/release.sh`).
   - Unzips the zip and starts it twice on Windows, macOS and Linux. The first start must install and the second must install nothing.
   - Only after that passes, publishes a GitHub Release with the zip and generated notes.
4. Pull requests and manual runs do steps 1–3 of the workflow, but never publish.

Local build of the same zip: `sh packaging/release.sh` or `packaging\release.bat`.

## Start files (`packaging/start.bat`, `packaging/start.sh`)

- The first start installs only what is missing: uv, Python 3.12, and the wheel as a uv tool. Later starts compare `uv tool list` with the wheel's version and install nothing.
- Windows fetches uv with the built-in `curl.exe` and `tar`. Don't use uv's PowerShell installer: it failed on CI runners, and locked-down machines block PowerShell scripts.
- Keep `.bat` files CRLF (`.gitattributes`); cmd `goto` labels can break with LF. `uv tool list` prints LF-only lines, so don't match them with `findstr /x`.
- Change these files only with the CI start test green on all three systems; Windows can't be tested on a Mac.

## Things that are easy to get wrong

- **No launch token.** The API guard (`api.py`, `guard`) allows only Host `127.0.0.1:<port>` / `localhost:<port>` and refuses requests a browser marks as cross-site (`Origin`, `Sec-Fetch-Site`). A request with neither header is a terminal (`workbench run`), which alone may name local files (`files_from_cli`).
- **New step keys in the pipeline schema** (`pipeline.py`) must also go into `api.py` `_step_json`, `web/src/editor/model.ts` and `web/src/editor/yaml.ts`. The editor writes YAML from its own model, so a key it doesn't know is dropped on save.
- **New run event kinds** need a case in `web/src/run/reducer.ts`. If the server folds them into the snapshot (`runner.fold`), the reducer must rebuild the same state, because the page replays events from the start.
- **Shared (reviews and hand-offs)** go through an optional database per project (`shared.py`, `handoff.py`). Only requests, reports, outputs and answers go there. Transcripts, sessions, costs and secrets stay local. Tests use a `sqlite:///` URL; Postgres has not been run against a real server yet.
- Settings that are secrets (webhook URLs, the database URL) live in `~/.workbench`, never in the project.
