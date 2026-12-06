"""Filters, name search, sorting, statistics and value shading of a run's applicant and program lists.

The lists paginate, so all of this runs on the server over every row, with numpy on the arrays of `runs.RunData`. A
`Table` describes a list: its number columns (filtered by a range), choice columns (groups, tiers, outcomes) and
text columns (names, filtered by what they contain). Its state lives in the URL query, so a filtered list can be
shared, and Back returns to the previous one:

    q=text                  the row's name contains the text, ignoring case
    <key>_min, <key>_max    a number column's range, both ends included
    <key>=value             a choice column's values (repeated for several)
    <key>=text              another text column (the name of the first choice ...) contains the text
    sort, order             the sort column and "asc" or "desc"

Attribute and weight columns are keyed "attr_<name>" and "weight_<name>" (their names are lowercase identifiers,
`params.KEY_PATTERN`). A value that does not parse is left out and reported (`TableQuery.problems`), never an error.
The statistics (minimum, mean, maximum) and the shading scale of each column are those of the filtered rows. The
same query downloads the filtered rows, in their order, as CSV (`csv_lines`).
"""

import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

import numpy as np
from django.http import QueryDict
from numpy.typing import NDArray

from .engine.numeric import quantiles
from .engine.pipeline import SideResult
from .population_csv import plain_csv_lines
from .runs import RunData

SHADE_STEPS = 5  # shading steps of a column, from its minimum to its maximum (styles.css: .shade-1 to .shade-5)
MAX_TEXT = 100  # characters of a text filter that are used
MAX_NUMBER = 32  # characters of a number in the query
UNRANKED = 10**9  # sort key of applicants without a match: after every rank

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]


@dataclass(frozen=True, eq=False)
class NumberColumn:
    """A column of numbers: filtered by a range, summarised by its minimum, mean and maximum, and shaded."""

    key: str
    label: str
    values: F64  # one per row; NaN where the row has no value (fidelity, the choice of an unmatched applicant)
    places: int = 3  # decimals shown
    integer: bool = False
    section: str = "columns"  # "columns", "attributes" or "weights": where its filter sits in the form
    help: str = ""  # its key in help_registry.COLUMNS
    shade: bool = True  # whether its cells are shaded (a column of the table, not only of the filters)

    @property
    def mean_places(self) -> int:
        """Return the decimals of the column's mean: one more than its values', at least one."""
        return max(self.places, 1) if self.integer else self.places

    @cached_property
    def bounds(self) -> tuple[float, float] | None:
        """Return the column's smallest and largest value over every row, or None if it has none."""
        finite = self.values[~np.isnan(self.values)]
        return (float(finite.min()), float(finite.max())) if finite.size else None

    @cached_property
    def overall(self) -> float | None:
        """Return the column's mean over every row, or None if it has no value."""
        finite = self.values[~np.isnan(self.values)]
        return float(finite.mean()) if finite.size else None

    @property
    def step(self) -> str:
        """Return the step of the column's filter inputs."""
        return "1" if self.integer else "any"


@dataclass(frozen=True, eq=False)
class ChoiceColumn:
    """A column of a few values (a group, a tier, an outcome): filtered by the values to keep."""

    key: str
    label: str
    codes: I64  # one per row: the index of its value in `choices`
    choices: tuple[tuple[str, str], ...]  # (value in the URL, label)
    help: str = ""

    @property
    def filters(self) -> bool:
        """Return whether the column can narrow the rows (it has more than one value); the CSV has it anyway."""
        return len(self.choices) > 1


@dataclass(frozen=True, eq=False)
class TextColumn:
    """A column of text (names): filtered by what it contains, ignoring case."""

    key: str
    label: str
    texts: Callable[[], Sequence[str]]  # the text of every row, computed only when the filter is used
    help: str = ""

    def contains(self, text: str) -> NDArray[np.bool_]:
        """Return, per row, whether its text contains `text` (ignoring case)."""
        folded = np.array([value.casefold() for value in self.texts()])
        found: NDArray[np.bool_] = np.char.find(folded, text.casefold()) >= 0
        return found


@dataclass(frozen=True, eq=False)
class Table:
    """A list of applicants or programs: its columns, how it sorts, and what its rows are called."""

    noun: str  # "applicants"
    singular: str  # "applicant"
    size: int
    search: TextColumn  # the name, searched by `q`
    numbers: tuple[NumberColumn, ...]
    choices: tuple[ChoiceColumn, ...]
    texts: tuple[TextColumn, ...]  # other text filters (the name of the first choice ...)
    sorts: dict[str, Callable[[], NDArray[Any]]]  # sort key -> the key of every row, computed when used
    default_sort: str = "index"

    def number(self, key: str) -> NumberColumn:
        """Return the number column `key`."""
        return next(column for column in self.numbers if column.key == key)

    def sections(self) -> list[tuple[str, list[NumberColumn]]]:
        """Return the number columns by section, in the order of the form."""
        return [
            (section, [column for column in self.numbers if column.section == section])
            for section in ("columns", "attributes", "weights")
            if any(column.section == section for column in self.numbers)
        ]


@dataclass
class TableQuery:
    """A list's filters, search and sort as read from the URL query."""

    ranges: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    fields: dict[str, str] = field(default_factory=dict)  # every filter field's text, to show in the form again
    problems: list[str] = field(default_factory=list)
    sort: str = "index"
    order: str = "asc"

    @property
    def active(self) -> int:
        """Return how many filters are in force (the search counts as one)."""
        return len(self.ranges) + len(self.choices) + len(self.texts)

    @property
    def column_filters(self) -> int:
        """Return how many filters other than the name search are in force."""
        return self.active - ("q" in self.texts)


def _format(value: float, places: int) -> str:
    """Return `value` with `places` decimals and thousands separators (no "-0")."""
    text = f"{value:,.{places}f}"
    return text[1:] if text.startswith("-") and not text.strip("-0.,") else text


def _number(text: str) -> float | None:
    """Return `text` as a finite number, or None if it is not one."""
    if len(text) > MAX_NUMBER:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def parse_query(table: Table, query: QueryDict) -> TableQuery:
    """Read a list's filters, search and sort from the URL query; report what is left out and why."""
    state = TableQuery()
    for column in table.numbers:
        ends: list[float | None] = []
        for end, word in (("min", "from"), ("max", "to")):
            name = f"{column.key}_{end}"
            text = query.get(name, "").strip()
            value = _number(text) if text else None
            if text and value is None:
                state.problems.append(f"{column.label} {word}: “{text[:MAX_NUMBER]}” is not a number.")
            elif text:
                state.fields[name] = text
            ends.append(value)
        if ends[0] is not None or ends[1] is not None:
            state.ranges[column.key] = (ends[0], ends[1])
    for choice in table.choices:
        known = {option for option, _label in choice.choices}
        wanted = [option for option in query.getlist(choice.key) if option]
        for option in wanted:
            if option not in known:
                state.problems.append(f"{choice.label}: there is no “{option[:MAX_TEXT]}”.")
        chosen = tuple(option for option, _label in choice.choices if option in wanted)
        state.fields.update({f"{choice.key}={option}": "on" for option in chosen})
        if chosen and len(chosen) < len(choice.choices):  # every value chosen keeps every row: no filter
            state.choices[choice.key] = chosen
    for text_column in (table.search, *table.texts):
        text = query.get(text_column.key, "").strip()[:MAX_TEXT]
        if text:
            state.texts[text_column.key] = text
            state.fields[text_column.key] = text
    sort = query.get("sort", table.default_sort)
    state.sort = sort if sort in table.sorts else table.default_sort
    state.order = "desc" if query.get("order") == "desc" else "asc"
    return state


def filter_rows(table: Table, state: TableQuery) -> I64:
    """Return the rows (ascending) that pass every filter."""
    keep = np.ones(table.size, dtype=np.bool_)
    for column in table.numbers:
        low, high = state.ranges.get(column.key, (None, None))
        if low is not None:
            keep &= column.values >= low  # NaN (no value) never passes a range
        if high is not None:
            keep &= column.values <= high
    for choice in table.choices:
        if choice.key in state.choices:
            codes = [
                index for index, (value, _label) in enumerate(choice.choices) if value in state.choices[choice.key]
            ]
            keep &= np.isin(choice.codes, codes)
    for text_column in (table.search, *table.texts):
        if text_column.key in state.texts and keep.any():
            keep &= text_column.contains(state.texts[text_column.key])
    rows: I64 = np.flatnonzero(keep).astype(np.int64)
    return rows


def sort_rows(table: Table, state: TableQuery, rows: I64) -> I64:
    """Return `rows` in the requested order; ties keep the row order (reversed when descending)."""
    keys = table.sorts[state.sort]()[rows]
    order = np.lexsort((rows, keys))
    if state.order == "desc":
        order = order[::-1]
    ordered: I64 = rows[order]
    return ordered


@dataclass(frozen=True)
class ColumnStats:
    """The minimum, mean and maximum of one column over the filtered rows (None without a value)."""

    column: NumberColumn
    count: int  # rows with a value
    low: float | None
    mean: float | None
    high: float | None
    overall: float | None  # the mean over every row, to compare with

    @property
    def texts(self) -> tuple[str, str, str, str]:
        """Return the minimum, mean, maximum and mean over every row as shown (a dash without a value)."""
        places, mean_places = self.column.places, self.column.mean_places
        overall = "\u2013" if self.overall is None else _format(self.overall, mean_places)
        if self.low is None or self.mean is None or self.high is None:
            return ("\u2013", "\u2013", "\u2013", overall)
        return (_format(self.low, places), _format(self.mean, mean_places), _format(self.high, places), overall)


def column_stats(table: Table, rows: I64) -> list[ColumnStats]:
    """Return each number column's statistics over `rows`."""
    stats = []
    for column in table.numbers:
        overall = column.overall
        values = column.values[rows]
        values = values[~np.isnan(values)]
        if values.size:
            low, mean, high = float(values.min()), float(values.mean()), float(values.max())
            stats.append(ColumnStats(column, int(values.size), low, mean, high, overall))
        else:
            stats.append(ColumnStats(column, 0, None, None, None, overall))
    return stats


def choice_counts(table: Table, rows: I64) -> list[dict[str, Any]]:
    """Return, per choice column with more than one value, how many of `rows` have each value."""
    summaries = []
    for choice in table.choices:
        if not choice.filters:
            continue
        counts = np.bincount(choice.codes[rows], minlength=len(choice.choices))
        total = max(int(rows.size), 1)
        summaries.append(
            {
                "column": choice,
                "counts": [
                    {"label": label, "count": int(count), "share": count / total}
                    for (_value, label), count in zip(choice.choices, counts, strict=True)
                ],
            }
        )
    return summaries


def shade_steps(stats: list[ColumnStats], rows: I64) -> list[dict[str, str]]:
    """Return per row of `rows` the shading class of each shaded column ("shade-1" ... "shade-5", or "").

    Each column has its own scale, from its minimum to its maximum over the filtered rows (`stats`), in
    SHADE_STEPS equal steps; a column whose values are all the same is not shaded.
    """
    shades: list[dict[str, str]] = [{} for _ in range(rows.size)]
    for stat in stats:
        column = stat.column
        if not column.shade or stat.low is None or stat.high is None or stat.high <= stat.low:
            continue
        values = column.values[rows]
        steps = np.clip(np.floor((values - stat.low) / (stat.high - stat.low) * SHADE_STEPS), 0, SHADE_STEPS - 1)
        for index, (value, step) in enumerate(zip(values.tolist(), steps.tolist(), strict=True)):
            shades[index][column.key] = "" if math.isnan(value) else f"shade-{int(step) + 1}"
    return shades


def active_filters(table: Table, state: TableQuery, query: QueryDict) -> list[dict[str, str]]:
    """Return each filter in force, in words, with the query that removes it (and goes back to page 1)."""

    def without(*names: str) -> str:
        remaining = query.copy()
        for name in (*names, "page"):
            remaining.pop(name, None)
        return remaining.urlencode()

    filters = []
    for text_column in (table.search, *table.texts):
        if text_column.key in state.texts:
            label = f"{text_column.label} contains “{state.texts[text_column.key]}”"
            filters.append({"label": label, "query": without(text_column.key), "fields": text_column.key})
    for choice in table.choices:
        if choice.key in state.choices:
            labels = [label for value, label in choice.choices if value in state.choices[choice.key]]
            label = f"{choice.label}: {', '.join(labels)}"
            filters.append({"label": label, "query": without(choice.key), "fields": choice.key})
    for column in table.numbers:
        if column.key in state.ranges:
            names = (f"{column.key}_min", f"{column.key}_max")
            low, high = (state.fields.get(name) for name in names)  # as typed
            if low and high:
                words = f"{low} to {high}"
            elif low:
                words = f"at least {low}"
            else:
                words = f"at most {high}"
            filters.append({"label": f"{column.label} {words}", "query": without(*names), "fields": " ".join(names)})
    return filters


def form_fields(table: Table, state: TableQuery) -> dict[str, Any]:
    """Return the controls of the filter form with what they show: the values in force, and the columns' ranges."""
    return {
        "choices": [
            {
                "column": choice,
                "options": [
                    {"value": value, "label": label, "checked": f"{choice.key}={value}" in state.fields}
                    for value, label in choice.choices
                ],
            }
            for choice in table.choices
            if choice.filters
        ],
        "texts": [{"column": column, "value": state.fields.get(column.key, "")} for column in table.texts],
        "sections": [
            {
                "key": section,
                "title": {"columns": "Columns", "attributes": "Attributes", "weights": "Weights"}[section],
                "help": columns[0].help,
                "ranges": [
                    {
                        "column": column,
                        "low": state.fields.get(f"{column.key}_min", ""),
                        "high": state.fields.get(f"{column.key}_max", ""),
                        "bounds": tuple(_format(end, column.places) for end in column.bounds or ()),
                    }
                    for column in columns
                ],
            }
            for section, columns in table.sections()
        ],
        "search": state.fields.get("q", ""),
    }


def download_query(query: QueryDict) -> str:
    """Return the query of the list's CSV download: its filters, search and sort, without the page."""
    kept = query.copy()
    for name in ("page", "page_size"):
        kept.pop(name, None)
    return kept.urlencode()


def _cells(column: NumberColumn, values: F64) -> list[str]:
    """Return a number column's values as CSV cells: whole numbers as such, others exactly, empty without a value."""
    if column.integer:
        return ["" if math.isnan(value) else str(int(value)) for value in values.tolist()]
    return ["" if math.isnan(value) else repr(value) for value in values.tolist()]


def csv_lines(table: Table, rows: I64) -> Iterator[str]:
    """Yield `rows` (in that order) as CSV lines, header first: the row number, the name, then every column.

    The headers are the columns' keys in the URL query (group, outcome, first_choice, strength, match_rank,
    attr_research ...); choices are written as in the query (us_md, matched, no_list), numbers exactly.
    """
    names = table.search.texts()
    choices = [[choice.choices[code][0] for code in choice.codes[rows].tolist()] for choice in table.choices]
    texts = [column.texts() for column in table.texts]
    numbers = [_cells(column, column.values[rows]) for column in table.numbers]
    header = [
        "number",
        "name",
        *(choice.key for choice in table.choices),
        *(column.key for column in table.texts),
        *(column.key for column in table.numbers),
    ]

    def body() -> Iterator[list[str]]:
        for position, row in enumerate(rows.tolist()):
            yield [
                str(row + 1),
                names[row],
                *(values[position] for values in choices),
                *(values[row] for values in texts),
                *(values[position] for values in numbers),
            ]

    return plain_csv_lines(header, body())


def clear_query(query: QueryDict) -> str:
    """Return the query that removes every filter but keeps the sort and the rows per page."""
    kept = QueryDict(mutable=True)
    for name in ("sort", "order", "page_size"):
        value = query.get(name)
        if isinstance(value, str) and value:
            kept[name] = value
    return kept.urlencode()


# --- The two lists ----------------------------------------------------------------------------------------------------


def _names(count: int, name: Callable[[int], str]) -> Callable[[], list[str]]:
    return lambda: [name(index) for index in range(count)]


def _floats(values: NDArray[Any]) -> F64:
    return np.asarray(values, dtype=np.float64)


def _count(key: str, label: str, values: NDArray[Any], help: str, *, shade: bool = True) -> NumberColumn:
    """Return a column of whole numbers (NaN where there is none)."""
    return NumberColumn(key, label, _floats(values), 0, True, help=help, shade=shade)


def _labelled_columns(
    keys: tuple[str, ...], values: F64, prefix: str, section: str, help: str
) -> tuple[NumberColumn, ...]:
    return tuple(
        NumberColumn(f"{prefix}_{key}", key, values[:, index], 2, section=section, help=help, shade=False)
        for index, key in enumerate(keys)
    )


def applicant_table(data: RunData, results: SideResult, program_results: SideResult) -> Table:
    """Return the applicants list of a finished run (`results` are the applicants', before interviews)."""
    a, p = data.population.applicants, data.population.programs
    totals = data.applicant_totals()
    index = np.arange(a.size, dtype=np.int64)
    fidelity = _floats(results.fidelity)
    numbers = [
        NumberColumn("strength", "Strength", _floats(a.strength), 3, help="applicants.strength"),
        NumberColumn("percentile", "Percentile", quantiles(a.strength) * 100, 0, help="applicants.percentile"),
    ]
    groups = tuple((name, name) for name in a.group_names)
    choices = [ChoiceColumn("group", "Group", a.group.astype(np.int64), groups, "applicants.group")]
    first = results.first_choice
    texts = [
        TextColumn("first_choice", "First choice", lambda: [p.name(int(j)) for j in first], "applicants.first_choice")
    ]
    group_order = np.argsort(np.argsort(np.array(a.group_names), kind="stable"))  # groups sort by name
    sorts: dict[str, Callable[[], NDArray[Any]]] = {
        "index": lambda: index,
        "name": (lambda: index) if a.names is None else (lambda: np.array(a.names)),
        "group": lambda: group_order[a.group],
        "strength": lambda: a.strength,
        "fidelity": lambda: np.where(np.isnan(fidelity), -np.inf, fidelity),
        "popularity": lambda: program_results.popularity,
    }
    if totals is not None:
        stage = totals
        matched = stage["match"] >= 0
        rank = np.where(matched, stage["match_rank"], 0).astype(np.float64)
        numbers += [
            _count("applications", "Applications", stage["applications"], "applicants.applications"),
            _count("interviews", "Interviews", stage["interviews"], "applicants.interviews"),
            _count(
                "match_rank", "Choice matched", np.where(matched, rank, np.nan), "applicants.match_rank", shade=False
            ),
        ]
        outcome = np.where(matched, 0, np.where(stage["list_length"] > 0, 1, 2)).astype(np.int64)
        outcomes = (("matched", "Matched"), ("unmatched", "Unmatched (had a list)"), ("no_list", "No rank order list"))
        choices.append(ChoiceColumn("outcome", "Outcome", outcome, outcomes, "applicants.match"))
        texts.append(
            TextColumn(
                "matched_to",
                "Matched to",
                lambda: [p.name(int(j)) if j >= 0 else "" for j in stage["match"]],
                "applicants.match",
            )
        )
        sorts |= {
            "applications": lambda: stage["applications"],
            "interviews": lambda: stage["interviews"],
            "match": lambda: np.where(matched, stage["match_rank"], UNRANKED),
        }
    numbers += [
        NumberColumn("fidelity", "Fidelity", fidelity, 3, help="applicants.fidelity"),
        _count("popularity", "Ranked first by", program_results.popularity, "applicants.popularity"),
        *_labelled_columns(a.keys, a.attributes, "attr", "attributes", "applicants.attributes"),
        *_labelled_columns(a.weight_keys, a.weights, "weight", "weights", "applicants.weights"),
    ]
    return Table(
        noun="applicants",
        singular="applicant",
        size=a.size,
        search=TextColumn("q", "Name", _names(a.size, a.name), "applicants.name"),
        numbers=tuple(numbers),
        choices=tuple(choices),
        texts=tuple(texts),
        sorts=sorts,
    )


def program_table(data: RunData, applicant_results: SideResult, results: SideResult) -> Table:
    """Return the programs list of a finished run (`results` are the programs', before interviews)."""
    a, p = data.population.applicants, data.population.programs
    totals = data.program_totals()
    index = np.arange(p.size, dtype=np.int64)
    fidelity = _floats(results.fidelity)
    numbers = [
        NumberColumn("quality", "Quality", _floats(p.quality), 3, help="programs.quality"),
        NumberColumn("percentile", "Percentile", quantiles(p.quality) * 100, 0, help="programs.percentile"),
        _count("capacity", "Positions", p.capacity, "programs.capacity"),
    ]
    tiers = tuple((name, name) for name in p.tier_names)
    choices = [ChoiceColumn("tier", "Tier", p.tier.astype(np.int64), tiers, "programs.tier")]
    first = results.first_choice
    texts = [
        TextColumn("first_choice", "First choice", lambda: [a.name(int(i)) for i in first], "programs.first_choice")
    ]
    tier_order = np.argsort(np.argsort(np.array(p.tier_names), kind="stable"))
    sorts: dict[str, Callable[[], NDArray[Any]]] = {
        "index": lambda: index,
        "name": (lambda: index) if p.names is None else (lambda: np.array(p.names)),
        "tier": lambda: tier_order[p.tier],
        "quality": lambda: p.quality,
        "capacity": lambda: p.capacity,
        "fidelity": lambda: np.where(np.isnan(fidelity), -np.inf, fidelity),
        "popularity": lambda: applicant_results.popularity,
    }
    if totals is not None:
        stage = totals
        filled = _floats(stage["filled"])
        fill = filled / np.maximum(p.capacity, 1) * 100
        numbers += [
            _count("applications", "Applications", stage["applications"], "programs.applications"),
            _count("interviews", "Interviews", stage["interviews"], "programs.interviews"),
            _count("filled", "Positions filled", filled, "programs.fill", shade=False),
            NumberColumn("fill", "Fill rate (%)", fill, 0, help="programs.fill_rate"),
        ]
        status = np.where(stage["filled"] >= p.capacity, 0, 1).astype(np.int64)
        statuses = (("full", "All positions filled"), ("unfilled", "Positions unfilled"))
        choices.append(ChoiceColumn("fill_status", "Fill", status, statuses, "programs.fill"))
        sorts |= {
            "applications": lambda: stage["applications"],
            "interviews": lambda: stage["interviews"],
            "fill": lambda: fill,
        }
    numbers += [
        NumberColumn("fidelity", "Fidelity", fidelity, 3, help="programs.fidelity"),
        _count("popularity", "Ranked first by", applicant_results.popularity, "programs.popularity"),
        *_labelled_columns(p.keys, p.attributes, "attr", "attributes", "programs.attributes"),
        *_labelled_columns(p.weight_keys, p.weights, "weight", "weights", "programs.weights"),
    ]
    return Table(
        noun="programs",
        singular="program",
        size=p.size,
        search=TextColumn("q", "Name", _names(p.size, p.name), "programs.name"),
        numbers=tuple(numbers),
        choices=tuple(choices),
        texts=tuple(texts),
        sorts=sorts,
    )
