"""Where a simulation's parameters came from (a preset or a parameter file), and what has changed since.

A simulation records its origin when a preset or a file sets its parameters (`origin_record`): the preset's key and
title, or the file's name, and the parameters as they were then, without the seed. `Simulation.origin` keeps it for
the draft and `SimulationRun.origin` a copy for each run. The parameter page compares the parameters with the record
(`origin_status`), so it can say "Preset: NRMP-like market, 3 changes" and list them, live while the parameters are
edited; a simulation with no record (created before origins were recorded) is matched against the built-in presets.
The record is not a parameter: it changes neither the results nor any fingerprint.
"""

from dataclasses import dataclass, field
from functools import cache
from typing import Any

from .help_registry import param_value
from .params import SimulationParams, iter_fields, list_fields, load_params
from .params_forms import form_name
from .presets import PRESETS, preset_params, saved_params

PRESET = "preset"
FILE = "file"
MAX_TITLE = 100


def origin_record(kind: str, title: str, params: SimulationParams, key: str = "") -> dict[str, Any]:
    """Return what a simulation stores about where its parameters came from.

    That is the kind ("preset" or "file"), the preset's key (built in, or "user:<id>" for a saved preset), the title
    shown, and the parameters as they were, without the seed.
    """
    return {"kind": kind, "key": key, "title": title[:MAX_TITLE], "params": saved_params(params)}


@cache
def _builtin_records() -> tuple[tuple[str, dict[str, Any]], ...]:
    """Return each built-in preset's key and parameters as a record stores them (computed once per process)."""
    return tuple((key, saved_params(preset_params(key))) for key in PRESETS)


def matching_preset(params: SimulationParams) -> str | None:
    """Return the key of the built-in preset whose parameters equal `params`, ignoring the seed, if there is one."""
    data = saved_params(params)
    return next((key for key, preset in _builtin_records() if preset == data), None)


def _get(data: Any, path: str) -> Any:
    """Return the value at a dotted path in nested dicts, or None where the path ends early."""
    for key in path.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _list_text(items: list[dict[str, Any]], other: list[dict[str, Any]]) -> str:
    """Return a list parameter in a few words: how many rows and their names; "other values" when only values differ."""
    names = [str(item.get("name") or item.get("key") or "") for item in items]
    text = f"{len(items)}: {', '.join(names)}" if any(names) else f"{len(items)} rows"
    same_names = names == [str(item.get("name") or item.get("key") or "") for item in other]
    return f"{text} (other values)" if same_names else text


def param_differences(a: SimulationParams, b: SimulationParams, *, seed: bool = True) -> list[dict[str, str]]:
    """Return the implemented parameters whose values differ between `a` and `b`, in the order of the parameter form.

    Each row has the parameter's path, section and title, both values as text ("a" and "b") and the anchor of its
    field in the parameter form. A list (the applicant groups, say) is one row, with its rows' names. The seed is one
    of the parameters unless `seed` is False.
    """
    data = [params.to_json_data() for params in (a, b)]
    sections = [name for name in SimulationParams.model_fields if name != "schema_version"]
    titles = {name: SimulationParams.model_fields[name].title or name for name in sections}
    found: list[tuple[int, int, dict[str, str]]] = []

    def add(path: str, title: str, mine: str, theirs: str, anchor: str) -> None:
        section = path.split(".")[0]
        row = {"path": path, "section": titles[section], "title": title, "a": mine, "b": theirs, "anchor": anchor}
        found.append((sections.index(section), len(found), row))

    for spec in iter_fields(SimulationParams):
        if not seed and spec.path == "run.seed":
            continue
        mine, theirs = (_get(side, spec.path) for side in data)
        if spec.implemented and mine != theirs:
            add(spec.path, spec.title, param_value(mine), param_value(theirs), f"id_{form_name(spec.path)}")
    for path, list_field, _item in list_fields():
        mine, theirs = (_get(side, path) or [] for side in data)
        if mine != theirs:
            title = list_field.title or path
            add(path, title, _list_text(mine, theirs), _list_text(theirs, mine), f"list-{form_name(path)}")
    return [row for _section, _order, row in sorted(found, key=lambda entry: entry[:2])]


@dataclass(frozen=True)
class OriginStatus:
    """Where parameters came from and what has changed since, as the pages show it.

    `recorded` is False when nothing was recorded and the parameters equal a built-in preset. `changes` compares the
    origin's parameters ("a") with the parameters shown ("b"); a change is "unsaved" when the parameters as edited
    differ from the saved ones there. `unsaved` counts every edit not saved (the seed too), `resettable` says whether
    the origin's parameters can be restored.
    """

    kind: str
    key: str
    title: str
    recorded: bool = True
    changes: list[dict[str, Any]] = field(default_factory=list)
    unsaved: int = 0
    resettable: bool = False

    @property
    def is_preset(self) -> bool:
        """Whether the parameters came from a preset (rather than a file)."""
        return self.kind == PRESET


def _origin_params(record: dict[str, Any], seed: int) -> SimulationParams | None:
    """Return the parameters a record stores, with `seed`, or None if there are none or they no longer load."""
    data = record.get("params")
    if not isinstance(data, dict):
        return None
    try:
        return load_params({**data, "run": dict(data.get("run") or {}) | {"seed": seed}})
    except ValueError, TypeError:  # pydantic's ValidationError is a ValueError
        return None


def origin_params(record: dict[str, Any], seed: int) -> SimulationParams | None:
    """Return the parameters of a simulation's origin with `seed` (to restore them), or None if there are none."""
    return _origin_params(record or {}, seed)


def origin_status(
    record: dict[str, Any], saved: SimulationParams, edited: SimulationParams | None = None
) -> OriginStatus | None:
    """Return where the parameters came from and what has changed since, or None if that is not known.

    `record` is a simulation's (or a run's) origin, `saved` its saved parameters and `edited` the parameters as being
    edited, if any (the preview); the changes are those of the edited parameters.
    """
    shown = edited or saved
    unsaved_paths = {row["path"] for row in param_differences(saved, edited)} if edited is not None else set()
    if not record or record.get("kind") not in (PRESET, FILE):
        key = matching_preset(saved)
        if key is None:
            return None
        base: SimulationParams | None = preset_params(key, seed=saved.run.seed)
        kind, title, recorded = PRESET, PRESETS[key].title, False
    else:
        key, kind, title, recorded = str(record.get("key") or ""), record["kind"], str(record.get("title") or ""), True
        base = _origin_params(record, saved.run.seed)
    rows = [] if base is None else param_differences(base, shown, seed=False)
    changes: list[dict[str, Any]] = [row | {"unsaved": row["path"] in unsaved_paths} for row in rows]
    return OriginStatus(
        kind=kind,
        key=key,
        title=title,
        recorded=recorded,
        changes=changes,
        unsaved=len(unsaved_paths),
        resettable=base is not None and recorded,
    )
