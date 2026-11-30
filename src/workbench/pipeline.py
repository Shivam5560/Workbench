"""Pipeline YAML schema: load, validate, list and save."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag, ValidationError, model_validator

AgentName = Literal["claude-code", "codex", "github-copilot"]
AGENT_DIRS: dict[AgentName, str] = {
    "claude-code": ".claude",
    "codex": ".codex",
    "github-copilot": ".github",
}
AGENT_LABELS: dict[AgentName, str] = {"claude-code": "Claude Code", "codex": "Codex", "github-copilot": "GitHub Copilot"}


class PipelineError(Exception):
    def __init__(self, path: Path, message: str, line: int | None = None):
        super().__init__(f"{path}{f':{line}' if line else ''}: {message}")
        self.path, self.line, self.message = path, line, message


ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
MODEL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/\[\]-]*$"  # no spaces or shell metacharacters: a .cmd shim reads the line
# Every level any agent offers; which ones a model takes comes from the agent (GET /api/agents/{name}/models).
Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
# How much of the agent's usual setup a step loads: everything, the project's only, or the least it can work with.
Context = Literal["full", "project", "lean"]
FieldKind = Literal["text", "longtext", "choice", "multichoice", "links", "files", "yesno"]


class FieldOption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    description: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _bare(cls, v):
        return {"label": v} if isinstance(v, str) else v


class InputField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID_PATTERN)
    label: str
    kind: FieldKind
    required: bool = False
    help: str | None = None
    default: Any = None
    options: list[FieldOption] = []

    @model_validator(mode="after")
    def _rules(self):
        k, d = self.kind, self.default
        labels = [o.label for o in self.options]
        if k in ("choice", "multichoice"):
            if len(labels) < 2:
                raise ValueError(f"field {self.id!r} needs at least 2 options")
        elif labels:
            raise ValueError(f"field {self.id!r}: only choice fields have options")
        if d is None:
            return self
        if k in ("files", "links"):
            raise ValueError("files and links fields take no default")
        if k == "yesno" and not isinstance(d, bool):
            raise ValueError("default must be true or false")
        if k == "choice" and d not in labels:
            raise ValueError("default must be one of the options")
        if k == "multichoice" and not (isinstance(d, list) and all(x in labels for x in d)):
            raise ValueError("default must be one of the options")
        return self


def field_json(f: InputField) -> dict:
    return f.model_dump(mode="json")


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID_PATTERN)
    name: str
    type: Literal["agent", "gate", "check", "action", "input"]
    agent: AgentName | None = None
    model: str | None = Field(default=None, pattern=MODEL_PATTERN)
    effort: Effort | None = None  # reasoning effort; None = the agent's own setting
    context: Context | None = None  # None = the pipeline's
    session: Literal["fresh", "continue"] | None = None  # continue: carry on the last same-agent step's session
    # a check only: the name of a machine set up on this computer (workbench.machines); None = here
    machine: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
    prompt: str | None = None
    run: str | None = None
    approver: Literal["run-owner"] = "run-owner"
    on_send_back: str | None = None
    stage: str | None = Field(default=None, min_length=1, max_length=40)  # a label grouping steps on the run graph
    linked_folders: list[str] = []
    fields: list[InputField] = []

    @model_validator(mode="after")
    def _needs(self):
        if "__" in self.id:  # graph.py names internal nodes "<id>__failed" / "<id>__ok"
            raise ValueError(f"step id {self.id!r} must not contain '__'")
        if self.type == "input":
            if not self.fields:
                raise ValueError(f"input step {self.id!r} needs fields")
            if self.prompt or self.run or self.agent:
                raise ValueError(f"input step {self.id!r} takes only fields")
            if self.on_send_back:
                raise ValueError(f"input step {self.id!r} cannot send back")
        elif self.fields:
            raise ValueError("only input steps have fields")
        if (self.model is not None or self.effort is not None) and self.type not in ("agent", "action"):
            raise ValueError(f"only agent and action steps take a model or effort (step {self.id!r})")
        if (self.context is not None or self.session is not None) and self.type not in ("agent", "action"):
            raise ValueError(f"only agent and action steps take a context or session (step {self.id!r})")
        if self.machine is not None and self.type != "check":
            raise ValueError(f"only check steps run on another machine for now (step {self.id!r})")
        if self.type in ("agent", "action") and not self.prompt:
            raise ValueError(f"{self.type} step {self.id!r} needs prompt")
        if self.type == "check" and not self.run:
            raise ValueError(f"check needs run (step {self.id!r})")
        return self


class Parallel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parallel: list[Step]

    @model_validator(mode="after")
    def _rules(self):
        if len(self.parallel) < 2:
            raise ValueError("parallel needs at least 2 steps")
        if any(s.type == "gate" for s in self.parallel):
            raise ValueError("gate cannot run in parallel")
        if any(s.type == "input" for s in self.parallel):
            raise ValueError("input cannot run in parallel")
        if any(s.session == "continue" for s in self.parallel):  # two steps would write one session at once
            raise ValueError("a step in a parallel group cannot continue a session")
        return self


def _kind(v) -> str:
    return "parallel" if (isinstance(v, dict) and "parallel" in v) or isinstance(v, Parallel) else "step"


Item = Annotated[
    Annotated[Step, Tag("step")] | Annotated[Parallel, Tag("parallel")], Discriminator(_kind)
]


def groups(p: Pipeline) -> list[list[Step]]:
    """Each top-level item as a list: a parallel group's steps, or the one step."""
    return [item.parallel if isinstance(item, Parallel) else [item] for item in p.steps]


def flat_steps(p: Pipeline) -> list[Step]:
    return [s for grp in groups(p) for s in grp]


class Pipeline(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    default: bool = False
    agent: AgentName = "claude-code"
    context: Context = "full"
    inputs: list[InputField] = []
    steps: list[Item]

    @model_validator(mode="after")
    def _cross(self):
        fids: set[str] = set()
        for f in all_fields(self):
            if f.id in fids:
                raise ValueError(f"duplicate field id {f.id!r}")
            fids.add(f.id)
        seen: dict[str, int] = {}
        for i, s in enumerate(flat_steps(self)):
            if s.id in seen:
                raise ValueError(f"duplicate id {s.id!r}")
            seen[s.id] = i
            if s.on_send_back is not None and seen.get(s.on_send_back, i) >= i:
                raise ValueError(f"on_send_back of {s.id!r} must point to an earlier step")
        return self


def all_fields(p: Pipeline) -> list[InputField]:
    return [*p.inputs, *(f for s in flat_steps(p) for f in s.fields)]


def station_numbers(p: Pipeline) -> dict[str, str]:
    return {s.id: f"{i:02d}" for i, s in enumerate(flat_steps(p), 1)}


def _line_of(text: str, loc: tuple) -> int | None:
    try:
        node = yaml.compose(text)
    except yaml.YAMLError:
        return None
    for key in loc:
        if isinstance(node, yaml.MappingNode):
            node = next((v for k, v in node.value if k.value == key), node)
        elif isinstance(node, yaml.SequenceNode) and isinstance(key, int):
            node = node.value[key]
        # else: a discriminator tag in loc, not a YAML key
    return node.start_mark.line + 1 if node is not None else None


def parse_pipeline_text(text: str, path: Path) -> Pipeline:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise PipelineError(path, str(getattr(e, "problem", e)), mark.line + 1 if mark else None) from e
    if not isinstance(data, dict):
        raise PipelineError(path, "pipeline file must be a YAML mapping", 1)
    try:
        return Pipeline.model_validate(data)
    except ValidationError as e:
        # ponytail: report one error; wrong values before missing fields, since they have a line of their own
        err = sorted(e.errors(), key=lambda x: x["type"] == "missing")[0]
        loc = err["loc"]
        msg = err["msg"].removeprefix("Value error, ")
        shown = ".".join(str(x) for x in loc if x not in ("step", "parallel") or x == loc[-1])
        raise PipelineError(path, f"{shown}: {msg}" if shown else msg, _line_of(text, loc)) from e


def load_pipeline(path: Path) -> Pipeline:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise PipelineError(path, f"cannot read file: {e}", None) from e
    return _parsed(text, Path(path))


@lru_cache(maxsize=256)  # keyed by the text itself, so an edited file is read afresh; a broken one is not kept
def _parsed(text: str, path: Path) -> Pipeline:
    return parse_pipeline_text(text, path)


def slugify_filename(name: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "pipeline") + ".yaml"


def list_pipelines(project: Path) -> tuple[list[tuple[Path, Pipeline]], list[PipelineError]]:
    ok: list[tuple[Path, Pipeline]] = []
    bad: list[PipelineError] = []
    for d in AGENT_DIRS.values():
        for f in sorted((Path(project) / d / "pipelines").glob("*.yaml")):
            try:
                ok.append((f, load_pipeline(f)))
            except PipelineError as e:
                bad.append(e)
    return ok, bad


def _dump_field(f: InputField) -> dict:
    d = f.model_dump(exclude_defaults=True)
    if "options" in d:
        d["options"] = [o.label if o.description is None else {"label": o.label, "description": o.description}
                        for o in f.options]
    return d


def _dump_step(s: Step) -> dict:
    d = s.model_dump(exclude_none=True, exclude={"fields"})
    if s.fields:
        d["fields"] = [_dump_field(f) for f in s.fields]
    if not d["linked_folders"]:
        del d["linked_folders"]
    if s.type != "gate":
        del d["approver"]
    return d


def save_pipeline(project: Path, p: Pipeline, filename: str) -> Path:
    if Path(filename).name != filename or not filename:
        raise ValueError(f"bad pipeline filename: {filename!r}")
    out = Path(project) / AGENT_DIRS[p.agent] / "pipelines" / filename
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "name": p.name,
        "default": p.default,
        "agent": p.agent,
        **({"inputs": [_dump_field(f) for f in p.inputs]} if p.inputs else {}),
        "steps": [
            {"parallel": [_dump_step(s) for s in i.parallel]} if isinstance(i, Parallel) else _dump_step(i)
            for i in p.steps
        ],
    }
    out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out
