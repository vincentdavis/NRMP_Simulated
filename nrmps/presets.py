"""Parameter presets: named starting points for a simulation (plan steps 4.2 and 4.6).

Built-in presets list only what they change from the defaults (`SimulationParams()`); `preset_params` validates the
result and keeps the simulation's seed, so applying a preset never draws a new market by accident. Every built-in
preset is validated by the tests and fits within the default size limit, so it runs without a worker.

Group templates (GROUP_TEMPLATES) are smaller starting points: applicant groups for a research question, which replace
a simulation's groups and keep every other parameter (`group_template_params`).

Users can also save a simulation's parameters as a preset of their own (`nrmps.models.SavedPreset`, stored without
the seed). `preset_options` lists both kinds for a user, and `resolve_preset` turns a choice into parameters: a
built-in preset's key, or "user:<id>" for a saved one.
"""

from dataclasses import dataclass, field
from typing import Any

from .params import DEFAULT_SEED, SimulationParams, load_params

GOLD_SILVER = [{"name": "gold", "count": 3, "boost": 0.8}, {"name": "silver", "count": 5, "boost": 0.4}]


def _one_measure(info: dict[str, float], *, self_assessment_noise_sd: float) -> dict[str, Any]:
    """Return the changes of a market with one measure on each side (the idealized and noisy markets), seen with `info`.

    One applicant group, so strength is a single normal distribution; complete agreement on quality alone (no fit,
    no personal taste, no attributes in the common score) and no surprises at the interview; the NRMP-like limits on
    applications and interviews, with no chance left in the choices: the same number of applications for everyone,
    the best interview offers accepted first, every interviewee ranked.
    """
    return {
        "applicants": {"groups": [{"name": "all", "share": 1.0}]},
        "prefs": {
            "applicant_pref_correlation": 1.0,
            "program_pref_correlation": 1.0,
            "attribute_weight_share": 0.0,
            "taste_share": 0.0,
        },
        "info": {"fit_shock_sd": 0.0, **info},
        "apps": {"self_assessment_noise_sd": self_assessment_noise_sd, "count_dist": "fixed"},
        "interview": {"acceptance_order": "best_first"},
        "rol": {"program_policy": "all_interviewed"},
    }


# The idealized market: one measure on each side, seen exactly before, at and after interviews, and applicants know
# where they stand. The two signal demos add signals to it.
IDEALIZED = _one_measure(
    {"applicant_pre_noise_sd": 0.0, "program_pre_noise_sd": 0.0, "interview_informativeness": 1.0},
    self_assessment_noise_sd=0.0,
)
# Gold and silver signals, sent to programs at the applicant's level first ("realistic") and read by every program.
SIGNALS_READ_BY_ALL = {"tiers": GOLD_SILVER, "program_use_share": 1.0}


@dataclass(frozen=True)
class Preset:
    """A named set of parameter changes from the defaults."""

    title: str
    description: str
    changes: dict[str, Any] = field(default_factory=dict)


PRESETS: dict[str, Preset] = {
    "nrmp_like": Preset(
        "NRMP-like market",
        "The defaults: 1,000 applicants in NRMP-like groups for 926 positions in 142 programs (1.08 applicants per "
        "position), moderate agreement on both sides, and noisy views before interviews.",
    ),
    "classroom": Preset(
        "Small classroom market",
        "60 applicants and 8 programs: quick to run, and small enough to follow every applicant and program.",
        {"market": {"n_applicants": 60, "n_programs": 8, "n_positions": 50}},
    ),
    "competitive": Preset(
        "Competitive specialty",
        "1,000 applicants for 667 positions in 103 programs (1.5 applicants per position), and programs that agree "
        "on whom they want: many applicants go unmatched.",
        {"market": {"n_programs": 103, "n_positions": 667}, "prefs": {"program_pref_correlation": 0.85}},
    ),
    "more_positions": Preset(
        "More positions than applicants",
        "1,000 applicants for 1,111 positions in 171 programs (0.9 applicants per position): nearly every applicant "
        "matches and many positions stay unfilled.",
        {"market": {"n_programs": 171, "n_positions": 1111}},
    ),
    "signals": Preset(
        "Preference signals",
        "Each applicant sends 3 gold and 5 silver signals to programs they apply to; 90% of programs read them "
        "when choosing whom to interview.",
        {"signals": {"tiers": GOLD_SILVER, "program_use_share": 0.9}},
    ),
    "perfect_information": Preset(
        "Perfect information",
        "No noise before or after interviews and no surprises at the interview: everyone ranks by their true "
        "preferences. A baseline for the effect of imperfect information.",
        {
            "info": {
                "applicant_pre_noise_sd": 0.0,
                "program_pre_noise_sd": 0.0,
                "interview_informativeness": 1.0,
                "fit_shock_sd": 0.0,
            }
        },
    ),
    "idealized": Preset(
        "Idealized market",
        "One measure on each side, seen exactly: applicants rank programs by quality alone and programs rank "
        "applicants by strength alone, with no taste and no noise at any stage. Applications and interviews keep the "
        "NRMP-like limits, so the match sorts the strongest applicants into the best programs as far as they allow.",
        IDEALIZED,
    ),
    "idealized_signals": Preset(
        "Idealized market with signals",
        "The idealized market with signals: each applicant sends 3 gold and 5 silver signals to programs at their own "
        "level, and programs pass over stronger applicants who did not signal them. Signals tell programs who would "
        "really come, so most of the idealized market's empty positions fill.",
        IDEALIZED | {"signals": SIGNALS_READ_BY_ALL, "invites": {"yield_protection": 2.0}},
    ),
    "signals_first": Preset(
        "Idealized market, signals first",
        "The same signals, but programs invite everyone who signalled them before anyone else. Positions fill, but "
        "weaker applicants who signalled take interviews from stronger ones who did not, so the strongest applicants "
        "usually match less often.",
        IDEALIZED | {"signals": SIGNALS_READ_BY_ALL, "invites": {"strategy": "signal_first"}},
    ),
    "noisy": Preset(
        "Noisy market",
        "The idealized market seen through heavy noise: every view of quality and strength is off by a random error "
        "three times their spread, too high or too low, interviews correct none of it, and applicants misjudge where "
        "they stand. Only the noise differs from the idealized market.",
        _one_measure(
            # The largest noise the parameters allow, kept through interviews to the rank order lists.
            {"applicant_pre_noise_sd": 3.0, "program_pre_noise_sd": 3.0, "interview_informativeness": 0.0},
            self_assessment_noise_sd=2.0,
        ),
    ),
    "noisy_applicants": Preset(
        "Noisy applicants, perfect programs",
        "The idealized market, but programs cannot judge applicants: every program sees each applicant's strength "
        "through a random error three times its spread, before and after interviews. Applicants see every program's "
        "quality exactly and know where they stand. Strength stops paying off: the strongest applicants, who apply "
        "only to the most sought-after programs, usually match less often than the weakest.",
        _one_measure(
            {"applicant_pre_noise_sd": 0.0, "program_pre_noise_sd": 3.0, "interview_informativeness": 0.0},
            self_assessment_noise_sd=0.0,
        ),
    ),
    "noisy_programs": Preset(
        "Noisy programs, perfect applicants",
        "The idealized market, but applicants cannot judge programs: every applicant sees each program's quality "
        "through a random error three times its spread, before and after interviews. Programs see every applicant's "
        "strength exactly, and applicants know where they stand. Who matches follows strength; where they match, "
        "much less so.",
        _one_measure(
            {"applicant_pre_noise_sd": 3.0, "program_pre_noise_sd": 0.0, "interview_informativeness": 0.0},
            self_assessment_noise_sd=0.0,
        ),
    ),
    "same_favourites": Preset(
        "Everyone wants the same programs",
        "High agreement on both sides (0.9): applicants want the same programs and programs the same applicants, "
        "so the top of the market is crowded.",
        {"prefs": {"applicant_pref_correlation": 0.9, "program_pref_correlation": 0.9}},
    ),
}
DEFAULT_PRESET = "nrmp_like"


@dataclass(frozen=True)
class GroupTemplate:
    """Applicant groups for a research question: they replace a simulation's groups and nothing else."""

    title: str
    question: str  # the question the groups help answer
    description: str  # what the groups are and what to set or watch
    groups: tuple[dict[str, Any], ...]
    needs_signals: bool = False  # the groups differ in signals, which need signal tiers to have any effect

    @property
    def summary(self) -> str:
        """Return the groups in brief: each name with its share and what it sets."""
        words = {
            "strength_mean": "strength mean {:+g}",
            "strength_sd": "strength SD {:g}",
            "applications_mean": "{:g} applications",
            "n_signals": "at most {} signals",
        }
        parts = []
        for group in self.groups:
            settings = [f"{group['share']:.0%}"] + [
                text.format(group[key]) for key, text in words.items() if key in group
            ]
            parts.append(f"{group['name']} ({', '.join(settings)})")
        return "; ".join(parts)


# Starting points for studying applicant groups (the parameter page's "Start from a template", and the guide's
# section on applicant groups). Each changes only applicants.groups; the shares add up to 1.
GROUP_TEMPLATES: dict[str, GroupTemplate] = {
    "nrmp_types": GroupTemplate(
        "NRMP applicant types",
        "How do US MD and DO seniors, US and international medical graduates fare?",
        "The default groups: US MD seniors, US DO seniors, US citizen and non-US citizen international medical "
        "graduates, and others, in NRMP-like shares, with the graduates of US schools judged stronger on average.",
        tuple(group.model_dump(exclude_defaults=True) for group in SimulationParams().applicants.groups),
    ),
    "one_group": GroupTemplate(
        "One group",
        "What happens when every applicant is alike, apart from chance?",
        "Every applicant in one group with one strength distribution: a baseline to compare groups with.",
        ({"name": "all", "share": 1.0},),
    ),
    "signal_users": GroupTemplate(
        "Signal users and non-users",
        "What does sending signals do for an applicant, everything else equal?",
        "Two halves of equal strength: one sends every signal the tiers allow, the other none. Needs signal tiers "
        "(Signals section); compare their interviews and match rates.",
        ({"name": "signals", "share": 0.5}, {"name": "no_signals", "share": 0.5, "n_signals": 0}),
        needs_signals=True,
    ),
    "application_volume": GroupTemplate(
        "Few and many applications",
        "Does applying to more programs help, and whom does it cost?",
        "Two halves of equal strength: one applies to 15 programs on average, the other to 60.",
        (
            {"name": "apps_15", "share": 0.5, "applications_mean": 15},
            {"name": "apps_60", "share": 0.5, "applications_mean": 60},
        ),
    ),
    "advising": GroupTemplate(
        "An advising intervention",
        "Would coaching a fifth of the applicants to apply more widely and signal change their match rate?",
        "A fifth of the applicants (advised) apply to 45 programs and send every signal; the rest apply to the "
        "overall mean and send at most 2. Needs signal tiers (Signals section).",
        (
            {"name": "advised", "share": 0.2, "applications_mean": 45},
            {"name": "usual", "share": 0.8, "n_signals": 2},
        ),
        needs_signals=True,
    ),
    "strength_gap": GroupTemplate(
        "A group judged weaker",
        "How much does a small gap in how programs judge a group change its match rate?",
        "A minority of 15% whose strength is 0.3 SD lower on average. The model cannot say whether such a gap is real "
        "or a bias in how programs judge the group: programs see strength only through it.",
        ({"name": "majority", "share": 0.85}, {"name": "minority", "share": 0.15, "strength_mean": -0.3}),
    ),
    "wide_spread": GroupTemplate(
        "Applicants hard to place",
        "Does a group of more varied applicants gain at the top what it loses at the bottom?",
        "A fifth of the applicants with the same average strength but a wider spread (SD 1.6 against 1), for example "
        "applicants from new schools or non-traditional paths.",
        ({"name": "typical", "share": 0.8}, {"name": "varied", "share": 0.2, "strength_sd": 1.6}),
    ),
}


def group_template_params(key: str, params: SimulationParams) -> SimulationParams:
    """Return `params` with the applicant groups of template `key` (raises KeyError for an unknown template)."""
    data = params.to_json_data()
    data["applicants"] = dict(data["applicants"]) | {"groups": [dict(group) for group in GROUP_TEMPLATES[key].groups]}
    return load_params(data)


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Return `base` with `changes` applied: nested groups are merged, anything else (lists too) replaced."""
    result = dict(base)
    for key, value in changes.items():
        result[key] = (
            _merge(result[key], value) if isinstance(value, dict) and isinstance(result.get(key), dict) else value
        )
    return result


def preset_params(key: str, seed: int = DEFAULT_SEED) -> SimulationParams:
    """Return the parameters of preset `key`, with `seed` as the run seed.

    Raises KeyError for an unknown preset.
    """
    data = _merge(SimulationParams().to_json_data(), PRESETS[key].changes)
    data["run"] = dict(data["run"]) | {"seed": seed}
    return load_params(data)


def preset_choices() -> list[tuple[str, str]]:
    """Return the presets as (key, title) choices."""
    return [(key, preset.title) for key, preset in PRESETS.items()]


USER_PREFIX = "user:"


@dataclass(frozen=True)
class PresetOption:
    """A preset a user can choose: built in or saved by the user."""

    key: str
    title: str
    description: str
    own: bool


def preset_options(user: Any) -> list[PresetOption]:
    """Return the built-in presets, then the user's saved presets by name."""
    options = [PresetOption(key, preset.title, preset.description, own=False) for key, preset in PRESETS.items()]
    if getattr(user, "is_authenticated", False):
        options += [
            PresetOption(f"{USER_PREFIX}{saved.pk}", saved.name, saved.description, own=True)
            for saved in user.presets.all()
        ]
    return options


def resolve_preset(user: Any, key: str, seed: int) -> tuple[str, SimulationParams]:
    """Return the title and parameters (with `seed`) of a preset option.

    Raises KeyError for an unknown option (or another user's preset), and pydantic's ValidationError for a saved
    preset that no longer fits the parameter schema.
    """
    if key in PRESETS:
        return PRESETS[key].title, preset_params(key, seed=seed)
    number = key.removeprefix(USER_PREFIX)
    if not key.startswith(USER_PREFIX) or not number.isdigit() or not getattr(user, "is_authenticated", False):
        raise KeyError(key)
    saved = user.presets.filter(pk=int(number)).first()
    if saved is None:
        raise KeyError(key)
    data = dict(saved.params)
    data["run"] = dict(data.get("run") or {}) | {"seed": seed}
    return saved.name, load_params(data)


def saved_params(params: SimulationParams) -> dict[str, Any]:
    """Return parameters as a saved preset stores them: the JSON without the seed (applying it keeps the seed)."""
    data = params.to_json_data()
    del data["run"]["seed"]
    return data
