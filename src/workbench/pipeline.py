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
    # continue: carry on the last same-agent step's session. handoff: start fresh with that step's summary only
    session: Literal["fresh", "continue", "handoff"] | None = None
    # a check only: the name of a machine set up on this computer (workbench.machines); None = here
    machine: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
    prompt: str | None = None
    prompt_file: str | None = None  # relative to the pipeline file's folder; read when the step runs
    run: str | None = None
    # an agent or action step only: a shell command run in the run's folder; a non-zero exit skips the step
    when: str | None = None
    # the same, decided by a small agent instead: a yes/no question; it may name {{ step.output }}
    when_ask: str | None = None
    approver: Literal["run-owner"] = "run-owner"
    on_send_back: str | None = None
    stage: str | None = Field(default=None, min_length=1, max_length=40)  # a label grouping steps on the run graph
    linked_folders: list[str] = []
    fields: list[InputField] = []
    # a check only: send its output to this earlier agent or action step and run again, up to max_attempts runs
    on_fail: str | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=10)  # None = 3
    # a teammate's git email: a gate they review, or steps they do on their computer (handoff.py)
    assign: str | None = Field(default=None, pattern=r"^[^\s@]+@[^\s@]+$", max_length=200)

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
        if (self.when is not None or self.when_ask is not None) and self.type not in ("agent", "action"):
            raise ValueError(f"only agent and action steps take a when or when_ask (step {self.id!r})")
        if self.when is not None and self.when_ask is not None:
            raise ValueError(f"step {self.id!r} takes when or when_ask, not both")
        if self.machine is not None and self.type != "check":
            raise ValueError(f"only check steps run on another machine for now (step {self.id!r})")
        if self.prompt is not None and self.prompt_file is not None:
            raise ValueError(f"step {self.id!r} takes prompt or prompt_file, not both")
        if self.prompt_file is not None and self.type not in ("agent", "action"):
            raise ValueError(f"only agent and action steps take a prompt_file (step {self.id!r})")
        if self.type in ("agent", "action") and not (self.prompt or self.prompt_file):
            raise ValueError(f"{self.type} step {self.id!r} needs prompt or prompt_file")
        if self.on_fail is not None and self.type != "check":
            raise ValueError(f"only check steps take on_fail (step {self.id!r})")
        if self.max_attempts is not None and self.on_fail is None:
            raise ValueError(f"max_attempts needs on_fail (step {self.id!r})")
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
        if any(s.on_fail for s in self.parallel):  # a loop back would reset the group from its middle
            raise ValueError("a check in a parallel group cannot use on_fail")
        if any(s.session == "continue" for s in self.parallel):  # two steps would write one session at once
            raise ValueError("a step in a parallel group cannot continue a session")
        if len({(s.assign or "").lower() for s in self.parallel}) > 1:  # a group is handed on whole or not at all
            raise ValueError("steps in a parallel group must be assigned to the same person")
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
        steps = {s.id: s for s in flat_steps(self)}
        group = {s.id: gi for gi, grp in enumerate(groups(self)) for s in grp}
        for s in steps.values():
            t = steps.get(s.on_fail) if s.on_fail else None
            if s.on_fail and (t is None or t.type not in ("agent", "action") or group[t.id] >= group[s.id]):
                raise ValueError(f"on_fail of {s.id!r} must point to an earlier agent or action step")
            check_output_refs(self, s, s.prompt or "")
            check_output_refs(self, s, s.when_ask or "")
        return self


OUTPUT_REF = re.compile(r"\{\{\s*([A-Za-z0-9][A-Za-z0-9._-]*)\.output\s*\}\}")
DEFAULT_TRIES = 3


def output_refs(text: str) -> list[str]:
    return OUTPUT_REF.findall(text)


def check_output_refs(p: Pipeline, s: Step, text: str) -> None:
    """Each {{ x.output }} in a step's prompt names an earlier step, outside its own group, that has an output."""
    steps = {x.id: x for x in flat_steps(p)}
    group = {x.id: gi for gi, grp in enumerate(groups(p)) for x in grp}
    for ref in output_refs(text):
        t = steps.get(ref)
        if t is None:
            raise ValueError(f"{s.id} refers to {ref}.output, but there is no step {ref}")
        if t.type in ("gate", "input"):
            raise ValueError(f"{s.id} refers to {ref}.output, but {ref} has no output")
        if group[ref] >= group[s.id]:
            raise ValueError(f"{s.id} refers to {ref}.output, which must be an earlier step")


HANDOFF = re.compile(r"^#{1,3}[ \t]*Handoff[ \t]*:?[ \t]*$", re.M | re.I)


def handoff(text: str) -> str:
    """What a later prompt gets of an output: the part after its last `## Handoff` heading, or all of it."""
    found = list(HANDOFF.finditer(text))
    part = text[found[-1].end():].strip() if found else ""
    return part or text


def handoff_sources(p: Pipeline, step: Step) -> list[Step]:
    """Who a `session: handoff` step may take its summary from, nearest first: earlier agent and action steps of
    the same agent, up to the first that always runs."""
    grps = groups(p)
    k = next(i for i, g in enumerate(grps) if any(s.id == step.id for s in g))
    agent, out = step.agent or p.agent, []
    for s in reversed([s for g in grps[:k] for s in g]):
        if s.type in ("agent", "action") and (s.agent or p.agent) == agent:
            out.append(s)
            if not (s.when or s.when_ask):
                break
    return out


def is_referenced(p: Pipeline, step_id: str, pipeline_path: Path) -> bool:
    """Whether a later prompt names {{ step_id.output }}. A prompt file that can't be read counts as not naming it."""
    for s in flat_steps(p):
        if s.session == "handoff" and any(x.id == step_id for x in handoff_sources(p, s)):
            return True
        try:
            if step_id in output_refs(step_prompt(s, pipeline_path) + (s.when_ask or "")):
                return True
        except OSError:
            pass
    return False


def render_outputs(text: str, outputs: dict[str, str]) -> tuple[str, list[str]]:
    """Put each referenced step's output in, in one pass (an output holding {{ }} is not expanded again).
    An output with a `## Handoff` section gives only that section."""
    missing: list[str] = []

    def sub(m: re.Match) -> str:
        if m.group(1) in outputs:
            return handoff(outputs[m.group(1)])
        missing.append(m.group(1))
        return f"({m.group(1)} has no output)"

    return OUTPUT_REF.sub(sub, text), missing


def project_of(pipeline_path: Path) -> Path:
    """<project>/<agent dir>/pipelines/x.yaml -> <project>; a file kept elsewhere: its own folder."""
    f = Path(pipeline_path).resolve()
    return f.parents[2] if f.parent.name == "pipelines" and len(f.parents) > 2 else f.parent


def prompt_path(step: Step, pipeline_path: Path) -> Path:
    return (Path(pipeline_path).resolve().parent / step.prompt_file).resolve()


def step_prompt(step: Step, pipeline_path: Path) -> str:
    """The step's instructions: its prompt, or its prompt file as it is now."""
    if step.prompt_file is None:
        return step.prompt or ""
    return prompt_path(step, pipeline_path).read_text(encoding="utf-8")


def rework_range(p: Pipeline, target: str, through: str | None = None) -> list[str]:
    """Step ids from the target's whole group (a send-back must reach every branch) up to `through`, inclusive."""
    order = flat_steps(p)
    grp = next(g for g in groups(p) if any(s.id == target for s in g))
    ids = [s.id for s in order[order.index(grp[0]):]]
    return ids[:ids.index(through) + 1] if through else ids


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
    p = _parsed(text, Path(path))
    _check_prompt_files(p, Path(path))  # not cached: a prompt file can appear or vanish while the YAML stays the same
    return p


def _check_prompt_files(p: Pipeline, path: Path) -> None:
    root = project_of(path)
    for s in flat_steps(p):
        if s.prompt_file is None:
            continue
        f = prompt_path(s, path)
        if not f.is_relative_to(root):
            raise PipelineError(path, f"step {s.id}: prompt_file {s.prompt_file} is outside the project")
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise PipelineError(path, f"step {s.id}: prompt_file not found: {s.prompt_file}") from None
        try:
            check_output_refs(p, s, text)
        except ValueError as e:
            raise PipelineError(path, f"step {s.id}: {e}") from None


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
