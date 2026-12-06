"""Outcomes by applicant group: the Applicant groups tab of a run (its table, key numbers and charts).

Everything is counted from the run's stored decisions (`engine.persistence.StageRecord`) and population, so nothing is
recomputed and no engine code is involved: per group, how many applicants it has and how strong they are, the
applications, signals, invitations, interviews and programs ranked per applicant, who got no interview, who had a
rank order list, who matched (the match rate is of applicants with a list, as the NRMP counts it), the choice they
matched to, and the quality of the programs they matched to. The match rate, the mean choice matched and the
interviews equal the engine's own `outcomes.by_group` (tested).

`group_rows` gives the rows, with a last row for all applicants; `group_outcomes_chart` and `group_funnel_chart` the
two charts' payloads with their summary sentences (`nrmps.charts.run_charts` names them "group_outcomes" and
"group_funnel").
"""

from typing import Any

import numpy as np
from numpy.typing import NDArray

from .engine.numeric import quantiles
from .runs import RunData

# The stages of the funnel chart: (key of a row, label), every value per applicant of the group.
FUNNEL_STAGES = (
    ("applications", "Applications"),
    ("signals", "Signals"),
    ("invitations", "Invitations"),
    ("interviews", "Interviews"),
    ("ranked", "Programs ranked"),
)
ALL = "All applicants"
SMALL_GROUP = 30  # the summaries warn that a group smaller than this can differ by chance alone


def _mean(values: NDArray[Any]) -> float | None:
    return float(values.mean()) if values.size else None


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _row(name: str, members: NDArray[np.bool_], per: dict[str, NDArray[Any]], n: int) -> dict[str, Any]:
    """Return the outcomes of the applicants in `members` (a mask over all applicants)."""
    count = int(members.sum())
    certified = members & per["certified"]
    matched = members & per["matched"]
    ranks = per["match_rank"][matched]
    with_list, got = int(certified.sum()), int(matched.sum())
    no_interview = int((members & (per["interviews"] == 0)).sum())
    return {
        "name": name,
        "applicants": count,
        "share": _ratio(count, n),
        "strength": _mean(per["strength"][members]),
        **{key: _mean(per[key][members].astype(np.float64)) for key, _label in FUNNEL_STAGES},
        "no_interview": no_interview,
        "no_interview_share": _ratio(no_interview, count),
        "certified": with_list,
        "matched": got,
        "unmatched": with_list - got,
        "match_rate": _ratio(got, with_list),
        "matched_share": _ratio(got, count),
        "first_choice_share": _ratio(int(np.count_nonzero(ranks == 1)), got),
        "mean_matched_rank": _mean(ranks.astype(np.float64)),
        "matched_quality": _mean(per["quality_percentile"][per["match_program"][matched]]),
    }


def group_rows(data: RunData) -> list[dict[str, Any]] | None:
    """Return each applicant group's outcomes, in the order of the groups, then a row for all applicants.

    None for a run without stage decisions (from before the match). Means are per applicant of the group, over all
    its applicants; the match rate is of those with a rank order list, the first-choice share and the mean choice of
    those who matched; matched_quality is the mean quality percentile (0 to 100) of the programs they matched to.
    """
    record = data.stages
    if record is None:
        return None
    applicants, programs = data.population.applicants, data.population.programs
    n = applicants.size
    match_program = np.asarray(record.match_program, dtype=np.int64)
    per: dict[str, NDArray[Any]] = {
        "strength": np.asarray(applicants.strength, dtype=np.float64),
        "applications": np.bincount(record.i, minlength=n),
        "signals": np.bincount(record.i[record.signal_tier >= 0], minlength=n),
        "invitations": np.bincount(record.i[record.invite_wave > 0], minlength=n),
        "interviews": np.bincount(record.i[record.accepted], minlength=n),
        "ranked": np.bincount(record.i[record.applicant_rank > 0], minlength=n),
        "certified": np.asarray(record.certified, dtype=np.bool_),
        "matched": match_program >= 0,
        "match_program": match_program,
        "match_rank": np.asarray(record.match_applicant_rank, dtype=np.int64),
        "quality_percentile": quantiles(np.asarray(programs.quality, dtype=np.float64)) * 100,
    }
    group = np.asarray(applicants.group, dtype=np.int64)
    rows = [_row(name, group == g, per, n) for g, name in enumerate(applicants.group_names)]
    return [*rows, _row(ALL, np.ones(n, dtype=np.bool_), per, n)]


def _percent(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def match_rate_range(rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return the groups with the highest and the lowest match rate (the first in order on a tie), or None."""
    rated = [row for row in rows[:-1] if row["match_rate"] is not None]
    if not rated:
        return None
    return max(rated, key=lambda row: row["match_rate"]), min(rated, key=lambda row: row["match_rate"])


def key_numbers(rows: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Return the tab's key numbers: the groups, the highest and lowest match rate and the gap, no interview."""
    groups, total = rows[:-1], rows[-1]
    numbers = [("Groups", f"{len(groups):,}", f"{total['applicants']:,} applicants")]
    extremes = match_rate_range(rows)
    if extremes is not None and len(groups) > 1:
        high, low = extremes
        gap = (high["match_rate"] - low["match_rate"]) * 100
        numbers += [
            ("Highest match rate", _percent(high["match_rate"]), high["name"]),
            ("Lowest match rate", _percent(low["match_rate"]), low["name"]),
            ("Gap", f"{gap:.1f} pts", "highest minus lowest"),
        ]
    else:
        numbers.append(("Match rate", _percent(total["match_rate"]), "of applicants with a rank order list"))
    return numbers


def group_outcomes_chart(data: RunData) -> dict[str, Any] | None:
    """Return the chart of who matched in each group: matched, a list but not matched, and no list."""
    rows = group_rows(data)
    if rows is None:
        return None
    groups, total = rows[:-1], rows[-1]
    names = [row["name"] for row in groups]
    payload = {
        "labels": names,
        "names": [f"Group {name}" for name in names],
        "unit": "applicants",
        "series": [
            {"name": "Matched", "role": "matched", "counts": [row["matched"] for row in groups]},
            {"name": "Not matched", "role": "strong", "counts": [row["unmatched"] for row in groups]},
            {
                "name": "No rank order list",
                "role": "neutral",
                "counts": [row["applicants"] - row["certified"] for row in groups],
            },
        ],
        "extra": [
            {"label": "Match rate with a list", "values": [row["match_rate"] for row in groups], "format": "share"},
            {"label": "Interviews per applicant", "values": [row["interviews"] for row in groups], "format": "mean"},
        ],
    }
    no_list = total["applicants"] - total["certified"]
    everyone = (
        f"Of all {total['applicants']:,} applicants, {total['matched']:,} matched ({_percent(total['match_rate'])} of "
        f"those with a rank order list) and {f'{no_list:,} had no list' if no_list else 'every applicant had a list'}."
    )
    small = [row["name"] for row in groups if row["applicants"] < SMALL_GROUP]
    extremes = match_rate_range(rows)
    if len(groups) == 1 or extremes is None:
        summary = f"All applicants are in one group, {names[0]}. {everyone}"
    else:
        high, low = extremes
        gap = (high["match_rate"] - low["match_rate"]) * 100
        summary = (
            f"Of the applicants with a rank order list, {high['name']} matched most often "
            f"({_percent(high['match_rate'])}) and {low['name']} least often ({_percent(low['match_rate'])}), "
            f"{gap:.1f} percentage points apart. {everyone}"
        )
    if small and len(groups) > 1:
        summary += (
            f" A group of fewer than {SMALL_GROUP} applicants ({', '.join(small)}) can be far off by chance alone."
        )
    return {"payload": payload, "summary": summary}


def group_funnel_chart(data: RunData) -> dict[str, Any] | None:
    """Return the chart of each group's path through the stages: applications to programs ranked, per applicant."""
    rows = group_rows(data)
    if rows is None:
        return None
    groups = rows[:-1]
    names = [row["name"] for row in groups]
    # Signals only when some were sent; programs ranked only when a list rule leaves interviews off some lists.
    ranked_differs = any(abs((row["ranked"] or 0) - (row["interviews"] or 0)) > 1e-9 for row in groups)
    shown = {"applications", "invitations", "interviews"}
    if rows[-1]["signals"]:
        shown.add("signals")
    if ranked_differs:
        shown.add("ranked")
    stages = [(key, label) for key, label in FUNNEL_STAGES if key in shown]
    payload = {
        "labels": names,
        "names": [f"Group {name}" for name in names],
        "unit": "per applicant",
        "series": [{"name": label, "values": [row[key] for row in groups]} for key, label in stages],
    }

    def spread(key: str, label: str) -> str:
        values = [(row[key], row["name"]) for row in groups if row[key] is not None]
        (low, low_name), (high, high_name) = min(values), max(values)
        if len(groups) == 1 or high - low < 0.05:
            return f"{label} per applicant: {high:.1f}"
        return f"{label} per applicant range from {low:.1f} ({low_name}) to {high:.1f} ({high_name})"

    told = [(key, label) for key, label in stages if key in {"applications", "signals", "interviews"}]
    summary = "; ".join(spread(key, label) for key, label in told) + "."
    return {"payload": payload, "summary": summary}
