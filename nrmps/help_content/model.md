---
title: The simulation model
order: 2
summary: Every stage of model {{model_version}}, with its formulas and a worked example.
seo_title: The simulation model of the residency Match
description: How the simulator models the Match: preferences, noisy information, applications, signals, interviews, rank order lists and the match, with formulas.
---

This is model {{model_version}} (engine {{engine_version}}). Values such as strength, quality and utility are on a
z-scale: 0 is average and 1 is one standard deviation above it. The full specification, with every formula and the
random-number recipe, is `docs/model_spec.md` in the [project repository]({{project_url}}).

## Applicants and programs

Applicants belong to groups (for example US MD seniors or international graduates), each with its share of the
applicants and a normal distribution of latent strength. Programs have a latent quality, optionally in tiers:

$$a_i = \mu_{g} + \sigma_{g}\, z_i, \qquad q_j = \mu_{t} + \sigma_q\, z'_j$$

You set the market as the NRMP reports it: the numbers of applicants $N$, programs $M$ and positions $P$. The
tightness follows, $N / P$ applicants per position, and so does the mean program size, $P / M$ positions per program.
The positions are spread over the programs so that every program has at least one: evenly, or with right-skewed
sizes as in the real Match.

Each applicant has a value for every *applicant attribute* programs evaluate (for example board_scores), and each
program one for every *program attribute* applicants evaluate (for example reputation). You set how closely each
attribute follows overall strength or quality, $\rho_k$:

$$x_{ik} = \rho_k\, \text{std}(a)_i + \sqrt{1-\rho_k^2}\; e_{ik}$$

The attribute program_size is the program's number of positions (on a log scale).

## Applicant groups

Groups are the kinds of applicant a study compares: US MD seniors and international graduates, say, or applicants
who signal and applicants who do not. Neither programs nor other applicants ever see a group itself, so a group
differs from the others only through its settings:

Share
: Its part of all applicants (the shares add up to 1).

Strength mean and SD
: The distribution of its applicants' latent strength, $a_i = \mu_g + \sigma_g z_i$ above. Strength is what programs
  value in an applicant: the applicant attributes follow it, the programs' common view of the applicant is built
  from it and the attributes, and with it their invitations and rank order lists. It also sets where applicants think
  they stand, which decides what counts as a reach or a safety program for them. Only the differences between the
  groups' means matter.

Applications (mean)
: How many programs its applicants apply to on average; blank uses the overall mean.

Signals
: The most signals its applicants send, filling the signal tiers in order; blank sends them all. Without signal
  tiers nobody signals, whatever the groups say.

Everything else is the same for every group: preferences over programs, the noise in what each side sees, the
application strategy, the interview limit and the rank order list rules. After a run, its **Applicant groups** tab
follows each group through every stage.

### Groups to study

On the simulation page, **Start from a group template**, under the groups' table, replaces the groups with one of
these and keeps every other parameter:

[[group_templates]]

Other comparisons fit the same settings. First-generation, under-represented or other demographic groups can be
compared through a difference in strength, applications or signals; the model cannot tell a real difference in
strength from a biased judgement of it, because programs see a group only through strength. Applicants from new
schools or non-traditional paths can be a group with a wider strength SD.

### What groups cannot represent

- **Couples**, who match together with joint rank order lists: not modelled yet.
- **Home-region or school-affiliation effects**: model {{model_version}} has no geography or affiliation term. A
  group's higher strength helps it at every program, not only at its home programs.
- **Programs that screen out a group** (visa sponsorship, policies on international graduates): programs never see
  the group.
- **Anything else per group**: how noisily programs see it (that grows with lower strength, not with the group), its
  application strategy, its interview limit or its rank order list rules are the same for everyone.

### Comparing with the real Match

In the 2026 Main Residency Match, 93.5% of the 20,934 active US MD seniors matched to a first-year (PGY-1) position,
93.2% of the 8,503 US DO seniors, 70.0% of the 4,210 US citizen international medical graduates and 56.4% of the
11,944 non-US citizen international medical graduates (NRMP, *2026 Main Residency Match By the Numbers*). The
default groups have shares like these and judge international graduates weaker on average, but they are not fitted
to these rates: a run's match rates by group are a check of the market, not a forecast.

## Preferences

Everyone weighs the other side's attributes. You set the average weights; each agent's weights are drawn around
them (a Dirichlet distribution), and the weight concentration sets how much they vary.

An applicant's **true utility** for a program has three parts: a view everyone shares (mostly the program's quality,
with some of its average-weighted attributes), $C_j$; the applicant's personal taste for the program's attributes,
$T_{ij}$; and a random personal fit, $\varepsilon_{ij}$. Each part has mean 0 and standard deviation 1:

$$u_{ij} = \sqrt{\rho}\; C_j + \sqrt{1-\rho}\,\left(\sqrt{\tau}\; T_{ij} + \sqrt{1-\tau}\; \varepsilon_{ij}\right)$$

- $\rho$, the **agreement**, is the average correlation between two applicants' utilities: 1 means everyone ranks
  programs the same way, 0 that preferences are purely personal.
- $\tau$ is the share of the personal part that comes from attribute taste rather than pure fit.

Programs value applicants the same way, with their own agreement: $v_{ji} = \sqrt{\rho_P}\, S_i + \dots$

## What each side sees before interviews

Before interviews each side sees the other with error:

$$\hat u_{ij} = u_{ij} + \sigma\, e_{ij}$$

$\sigma$ is the noise in utility SD units: 0 is perfect information, 0.5 keeps a correlation of about 0.89 with the
truth, since the correlation is $1/\sqrt{1+\sigma^2}$. Optionally less-known programs and applicants are seen with
more error (visibility), and part of the error can be shared by everyone judging the same program or applicant
(herding). Each side ranks everyone on the other side by these views; exact ties are broken by seeded random keys.

## Applications and signals

Each applicant applies to $k_i$ programs: a fixed number, or a number drawn around the mean you set. They choose
from their pre-interview ranking: the best $k_i$ programs, every program, random ones, or a **portfolio** of reach,
target and safety programs. For the portfolio, each applicant judges their own standing with some error, and a
program is a reach if its prestige is above that standing by more than the target band, a safety if it is below by
more than the band, and a target otherwise.

Applicants can send preference signals in tiers (for example 3 gold and 5 silver) to programs they applied to: to
their favourites, to realistic choices first, or at random. A share of programs read signals.

## Invitations

Each program has $s_j = \lceil m\, c_j \rceil$ interview slots, where $c_j$ is its number of positions and $m$ the
interviews per position. It screens its applications with a score: its pre-interview view of the applicant, plus
the signal's boost when the applicant signalled it and it reads signals, or minus a **yield protection** penalty for
applicants who look too strong for it (who might go elsewhere).

Programs invite in waves: in each wave a program with open slots invites up to 20% more applicants than it has open
slots, by screening score (or signalled applicants first, or at random above a threshold, depending on the strategy).
Applicants go through their new invitations, the best ones or the first ones first, and accept while they are under
their interview cap and the program still has an open slot; otherwise they decline and the slot goes to a later wave.

## Interviews

An interview reveals a fit neither side knew about, and shrinks each side's pre-interview error:

$$u^*_{ij} = u_{ij} + \sigma_{\text{fit}}\, f_{ij}, \qquad \tilde u_{ij} = u^*_{ij} + (1-\kappa)\, e_{ij}$$

$u^*$ is the **realised utility**, which includes the fit; $\tilde u$ is the **post-interview view**. The interview
informativeness $\kappa$ sets how much of the old error disappears: 0 leaves it all, 1 removes it (the applicant then
knows $u^*$ exactly). Programs are symmetric.

## Rank order lists

Applicants rank the programs where they interviewed by their post-interview view: all of them, the top $k$, those
above a reservation utility, or all of them with the ones they are less likely to match moved down
(likelihood weighted). Programs rank the applicants they interviewed, leaving out a bottom share (do not rank) or
those below a threshold. Applicant lists hold at most 300 programs; applicants with a list take part in the match.

## The match

Applicant-proposing deferred acceptance, as the NRMP (see [How the Match works](/help/nrmp/)), or program-proposing
for comparison. Every run checks that the match is stable, respects capacities and lists and, when both proposing
sides run, that they match the same applicants and fill each program equally (the rural hospitals theorem). The
[validation report]({{project_url}}/blob/main/docs/VALIDATION.md) repeats the checks on hundreds of random markets
against an independent solver.

## Randomness and reproducibility

Every random draw comes from its own stream, derived from the seed, so the same parameters and seed give exactly the
same results, and changing one parameter changes only what depends on it: changing the noise before interviews does
not change the applicants or programs; changing interview informativeness does not change who applied or who was
invited. Pair-level draws use a counter-based generator, so any pair's values can be recomputed on their own.

## A worked example

With the default parameters and seed 42, the engine gives these values for the first applicant and the first
program. The sum below is the engine's own utility, not a recomputation.

[[worked_example]]
