"""The live preview beside the parameter form (plan step 4.2): what draft parameters give before anything runs.

`market_preview` returns the market's size and tightness, the interview slots and applications they imply, the size
limit, the parameters' warnings, small inline-SVG pictures of the distributions they ask for: applicant strength
and program quality (the normal mixtures of the groups and tiers) and positions per program (drawn exactly as a run
would, from the seed), and each applicant group's settings in plain words (`group_lines`, also on a run's Applicant
groups tab). The simulation page shows it for the saved parameters and asks for it again, with HTMX, as
the form is edited.
"""

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.special import ndtr

from .charts import program_sizes
from .engine.numeric import largest_remainder
from .engine.population import PopulationError, generate_capacities
from .limits import market_size_error, max_pairs
from .models import PopulationUpload
from .params import ParamWarning, SimulationParams, tightness_warning
from .params_forms import IMPLEMENTED_SECTIONS

WIDTH, HEIGHT = 240, 56  # the SVG viewBox of every picture
POINTS = 81


@dataclass
class Picture:
    """A small SVG picture: a filled density curve (`path`) or histogram bars (`bars`), with its range."""

    title: str
    description: str
    low: str
    high: str
    path: str = ""
    bars: list[dict[str, str]] = field(default_factory=list)  # SVG attributes, already formatted


@dataclass(frozen=True)
class GroupLine:
    """One applicant group's settings in plain words: who is in it, how strong, how many applications and signals."""

    name: str
    share: float
    applicants: int
    strength: str
    applications: str
    signals: str

    @property
    def settings(self) -> str:
        """Return the group's settings in three short sentences (without its name and size)."""
        return f"Strength: {self.strength}. Applications: {self.applications}. Signals: {self.signals}."


def _strength_words(groups: list[Any], index: int) -> str:
    """Return where group `index`'s typical applicant stands among all applicants, with its mean and SD."""
    group = groups[index]
    numbers = f"mean {group.strength_mean:+.2f}, SD {group.strength_sd:.2f}"
    if len(groups) == 1:
        return f"one normal distribution for every applicant ({numbers})"
    # The share of all applicants weaker than the group's median applicant, under the mixture of the groups.
    below = sum(
        other.share * float(ndtr((group.strength_mean - other.strength_mean) / other.strength_sd)) for other in groups
    )
    return f"its middle applicant is stronger than about {below:.0%} of all applicants ({numbers})"


def _applications_words(params: SimulationParams, group: Any, programs: int) -> str:
    """Return how many programs a member of the group applies to."""
    if params.apps.strategy == "all":
        return "every program (the application strategy is to apply to all)"
    mean = params.apps.mean if group.applications_mean is None else group.applications_mean
    words = f"{mean:g} on average" + (" (the overall mean)" if group.applications_mean is None else "")
    if mean > programs:
        words += f", at most the {programs:,} programs there are"
    return words


def _signals_words(params: SimulationParams, group: Any) -> str:
    """Return how many signals a member of the group sends."""
    tiers = params.signals.tiers
    total = sum(tier.count for tier in tiers)
    limit = group.n_signals
    if not total:
        if limit:
            return f"up to {limit}, but no signal tiers are set, so none"
        return "none (no signal tiers are set)"
    names = ", ".join(f"{tier.count} {tier.name}" for tier in tiers)
    if limit is None or limit >= total:
        return f"all {total} ({names})"
    if limit == 0:
        return "none"
    return f"{limit} of the {total} ({names}), filling the tiers in order"


def group_lines(
    params: SimulationParams, applicants: int | None = None, programs: int | None = None
) -> list[GroupLine]:
    """Return each applicant group's settings in plain words, for `applicants` applicants (default: the market's)."""
    groups = list(params.applicants.groups)
    n = params.market.n_applicants if applicants is None else applicants
    m = params.n_programs() if programs is None else programs
    sizes = largest_remainder(n, [group.share for group in groups])
    return [
        GroupLine(
            name=group.name,
            share=group.share,
            applicants=int(sizes[index]),
            strength=_strength_words(groups, index),
            applications=_applications_words(params, group, m),
            signals=_signals_words(params, group),
        )
        for index, group in enumerate(groups)
    ]


@dataclass
class MarketPreview:
    """What a set of parameters gives, for the preview panel."""

    applicants: int
    programs: int
    positions: int | None
    applicants_per_position: float | None
    positions_per_program: float | None
    pairs: int
    max_pairs: int
    size_error: str | None
    applications: int
    signals: int
    interview_slots: int | None
    applicant_cap: int
    sources: dict[str, str]
    warnings: list[ParamWarning]
    pictures: list[Picture]
    sizes_chart: dict[str, Any] | None = None  # positions per program, for the Market section (charts.program_sizes)
    groups: list[GroupLine] = field(default_factory=list)  # the applicant groups in words, under their table


def _density(components: list[tuple[float, float, float]], title: str, what: str) -> Picture:
    """Return the picture of a mixture of normals (share, mean, sd) over mean ± 3.5 SD."""
    spread = [(share, mean, max(sd, 0.05)) for share, mean, sd in components if share > 0]
    low = min(mean - 3.5 * sd for _share, mean, sd in spread)
    high = max(mean + 3.5 * sd for _share, mean, sd in spread)
    x = np.linspace(low, high, POINTS)
    y = np.zeros(POINTS)
    for share, mean, sd in spread:
        y += share * np.exp(-0.5 * ((x - mean) / sd) ** 2) / (sd * math.sqrt(2 * math.pi))
    peak = float(y.max()) or 1.0
    xs = (x - low) / (high - low) * WIDTH
    ys = HEIGHT - 2 - y / peak * (HEIGHT - 4)
    points = " ".join(f"L{a:.1f},{b:.1f}" for a, b in zip(xs, ys, strict=True))
    path = f"M0,{HEIGHT} {points} L{WIDTH},{HEIGHT} Z"
    means = ", ".join(f"{share:.0%} around {mean:+.2f} (SD {sd:.2f})" for share, mean, sd in components if share > 0)
    return Picture(title, f"{what}: {means}.", f"{low:.1f}", f"{high:.1f}", path=path)


def _capacities(params: SimulationParams, programs: int, positions: int) -> np.ndarray | None:
    """Return the positions per program, drawn from the seed as a run would."""
    try:
        return generate_capacities(params, params.run.seed, 0, programs, positions)
    except PopulationError, ValueError:
        return None


def _capacity_picture(capacity: np.ndarray, programs: int) -> Picture:
    """Return the small histogram of positions per program."""
    counts, edges = np.histogram(capacity, bins=min(20, max(1, int(capacity.max() - capacity.min()) + 1)))
    peak = int(counts.max()) or 1
    width = WIDTH / counts.size
    bars = []
    for k, count in enumerate(counts.tolist()):
        height = count / peak * (HEIGHT - 4)
        bars.append(
            {
                "x": f"{k * width:.2f}",
                "y": f"{HEIGHT - height:.2f}",
                "width": f"{width * 0.9:.2f}",
                "height": f"{height:.2f}",
            }
        )
    description = (
        f"Positions per program: {programs:,} programs from {int(capacity.min())} to {int(capacity.max())} positions, "
        f"median {float(np.median(capacity)):g}."
    )
    return Picture("Positions per program", description, f"{edges[0]:g}", f"{edges[-1]:g}", bars=bars)


def market_preview(params: SimulationParams, uploads: dict[str, PopulationUpload]) -> MarketPreview:
    """Return what `params` give, with the uploaded sides (if any) in place of generated ones."""
    upload_a, upload_p = uploads.get("applicants"), uploads.get("programs")
    applicants = upload_a.rows if upload_a else params.market.n_applicants
    positions = None if upload_p else params.n_positions()
    programs = upload_p.rows if upload_p else params.n_programs()
    slots = None if positions is None else math.ceil(params.invites.interviews_per_position * positions - 1e-9)
    applications = programs if params.apps.strategy == "all" else min(programs, round(params.apps.mean))
    pictures = []
    if not upload_a:
        groups = params.applicants.groups
        pictures.append(
            _density(
                [(g.share, g.strength_mean, g.strength_sd) for g in groups],
                "Applicant strength",
                "Applicant strength by group",
            )
        )
    sizes_chart = None
    if not upload_p:
        sd = params.programs.quality_sd
        tiers = [(t.share, t.quality_mean, sd) for t in params.programs.tiers] or [(1.0, 0.0, sd)]
        pictures.append(_density(tiers, "Program quality", "Program quality by tier"))
        if positions is not None and (capacity := _capacities(params, programs, positions)) is not None:
            pictures.append(_capacity_picture(capacity, programs))
            sizes_chart = program_sizes(capacity, params.run.seed)
    implemented = set(IMPLEMENTED_SECTIONS)
    # The tightness warning counts uploaded applicants as they are.
    warnings = [w for w in params.warnings() if w.path.split(".")[0] in implemented and w.path != "market.n_positions"]
    if positions is not None and (note := tightness_warning(applicants, positions)):
        warnings.insert(0, ParamWarning("market.n_positions", note))
    return MarketPreview(
        applicants=applicants,
        programs=programs,
        positions=positions,
        applicants_per_position=None if positions is None else applicants / positions,
        positions_per_program=None if positions is None else positions / programs,
        pairs=applicants * programs,
        max_pairs=max_pairs(),
        size_error=market_size_error(applicants, programs),
        applications=applications,
        signals=sum(tier.count for tier in params.signals.tiers),
        interview_slots=slots,
        applicant_cap=params.interview.applicant_cap,
        sources={
            "applicants": "uploaded" if upload_a else "generated",
            "programs": "uploaded" if upload_p else "generated",
        },
        warnings=warnings,
        pictures=pictures,
        sizes_chart=sizes_chart,
        groups=[] if upload_a else group_lines(params, applicants, programs),
    )
