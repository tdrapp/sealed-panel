# sealed-panel

[![CI](https://github.com/tdrapp/sealed-panel/actions/workflows/ci.yml/badge.svg)](https://github.com/tdrapp/sealed-panel/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

Version 0.5.0. What changed in each release: [CHANGELOG.md](CHANGELOG.md).

Grade a piece of writing with blind panels of LLM judges, then let a sealed panel give the final
grade.

## What it is

An author who grades their own work is generous to it, and that holds for an agent revising a
text as much as for a person. Handing the grade to an LLM judge helps only partly: a judge sees
the scores it gave before, learns which version is the newest, drifts toward the author's
framing, and can be asked again until it says what the author hoped.

sealed-panel is the deterministic half of an evaluation loop. It freezes a rubric, writes blind
briefs for a fresh panel of judges every round, checks each judge's reply by code, applies a
stop rule, and takes the grade from a sealed panel that never saw the loop. The calling agent
(or person) orchestrates. Every re-roll path through the CLI that this version knows of is
refused, or flagged in the report where it cannot be checked. The threat model is an agent
under optimisation pressure driving the CLI to get a better grade, not a person editing the
run's files by hand.

The test suite is checked by mutation: `tools/mutation_check.py` switches off one refusal,
bound or boundary at a time and requires the suite to fail on each. Of its 448 mutations, 446
are killed; the two that survive are redundant guards, kept as defence in depth, listed in the
tool with the guard that makes each redundant, and not counted as tested. CI runs it on every
pull request.

It is a Python package with no runtime dependencies and a CLI, plus an agent skill that drives
it. An optional MCP server serves the same commands to an agent host, and a judge runner can
start a judge command of your choice once per brief.

## Use cases

Anything a reader judges and you can describe with a persona and a purpose: CVs and cover
letters, pitches, emails and messages, essays, plans and design docs, and the outputs of a
prompt you are tuning.

Three ways to drive it. A person or an agent at a terminal runs the `sealed-panel` command. An
agent host calls the same steps as MCP tools (`sealed-panel mcp`) and launches its own judges,
or lets the judge runner do it. A pipeline with no agent at all calls the Python library, and
the runner sends each brief to your model's API through a judge command you write. See
[Integrations](#integrations).

## When not to use it

It is not a code review tool: a diff needs tests and a reviewer who runs the code. It is not a
benchmark harness either: for a dataset of thousands of items, use an evaluation framework
built for statistics over many samples. sealed-panel is for one text at a time, where the
only repetitions are the judges.

## Key principles

The author never grades. The author drafts the rubric and revises the text; the grade comes
from judges who did not write it, and the author reads their findings, not their numbers.

Every brief goes to a new judge context. Item labels and item order are shuffled per judge,
reading stances rotate, and no brief carries a score, a round number, or which item is the
candidate. A deliberately bad version, the control, rides in every brief: a judge who scores it
above 2 on average is discarded. An optional known-good text, validated by the user, checks the
other side.

The rubric is anchored and frozen. Each dimension has anchors at 1, 3 and 5 written as evidence
on the page. The spec, its facts and the configuration are hashed at `init`, and any later
change stops every command. Settings that guard the protocol have hard bounds, and the report
lists every setting that differs from the defaults.

Each score must cite the item verbatim, and the quote is checked by code: a quote that is not in
the item voids the score; more than a third of void quotes, or one on the candidate, discard the
judge. Each score also carries the severity of the worst flaw on that dimension. A blocking flaw
caps it at 3, a material flaw at 4, so a 5 means no material flaw.

The loop stops on one of three conditions. CONVERGED: every median is 5 and every instrument
passed. PLATEAU: two rounds running, the best paired gain was below the noise. Paired gains
are medians of integer differences and move in steps of 0.5, so with the noise between its 0.5
floor and 1 this means no dimension gained a full point, two rounds running. CAP: the round
limit was reached. Then a sealed panel of fresh judges the loop never fed gives the grade, once
per run.

## How a run works

```
 spec.json --> init (validate, freeze, hash)
                 |
                 v
         +--> brief round N ------> one blind brief per judge
         |        |                 (shuffled labels and order, control planted)
         |        v
         |   judges reply --------> record (whole brief, quotes, severity, control)
         |        |
         |        v
         |   aggregate round N ---> medians, paired gain, noise, findings file
         |        |
         |        v
         |     status
         |      |    |
         | CONTINUE  CONVERGED / PLATEAU / CAP
         |      |                 |
         +-- author revises       v
             from findings     brief --sealed --> fresh judges --> record --> aggregate
                                                                                |
                                                                                v
                                                                             report
```

## Install

sealed-panel needs Python 3.11 or later and has no runtime dependencies. The MCP server is an
optional extra. It runs on macOS and Linux; Windows is not supported (the judge runner and the
seat lock rely on POSIX process groups and `fcntl.flock`), and the code holds no Windows path.

From GitHub, at a release tag:

```sh
pip install 'sealed-panel @ git+https://github.com/tdrapp/sealed-panel@v0.5.0'
# plus the MCP server:
pip install 'sealed-panel[mcp] @ git+https://github.com/tdrapp/sealed-panel@v0.5.0'
# run the server without installing it:
uvx --from 'sealed-panel[mcp] @ git+https://github.com/tdrapp/sealed-panel@v0.5.0' sealed-panel mcp
```

From the package index, once published:

```sh
pip install sealed-panel
pip install 'sealed-panel[mcp]'
uvx --from 'sealed-panel[mcp]==0.5.0' sealed-panel mcp
```

Pin a `uvx` line to an exact version or tag, as above: an unpinned one runs whatever is newest
the day it starts, and this tool decides which judge reads your text.

From source, with uv:

```sh
git clone https://github.com/tdrapp/sealed-panel
cd sealed-panel
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e .
source .venv/bin/activate
sealed-panel --version
```

## Quick start

**In one command.** With a judge command configured (`[judge] command`; see
`examples/runner/judge.toml`), one command gives a one-shot sealed grade: it freezes a new run,
briefs the sealed panel, runs one fresh judge process per brief and aggregates.

```sh
sealed-panel grade spec.json draft.md --control control.md --config judge.toml
```

It prints the grade, then the path of `grade.json`, the machine-readable result, and exits 0
for a grade that stands, 1 when the judges left the panel without a grade (a judge that
failed, too few valid replies), 2 for a refusal (a text that addresses a judge among them).
Without `--run`, the run is a fresh temporary directory. From Python, `grade()` does the same
([docs/api.md](docs/api.md)). It takes no instrument reading: a spec with measured criteria,
like the example below, goes through the steps.

**Step by step.**

This walks the synthetic example in `examples/announcement`: an internal email announcing a
build cache, graded for a busy engineering manager. Run it from a clone of the repository, so
the example files are at hand. The example spec sets `max_rounds` to 1 and
`judges_per_persona` to 2 to keep the walk short; the defaults are 6 and 3, and the report
lists both as settings that differ from the defaults.

**1. Freeze the rubric.**

```sh
sealed-panel init runs/announcement --spec examples/announcement/spec.json
```

```
frozen: rubric sha256 0d16bd433b43c40589650a77440c124bd3a50c236a09198dd824ff4dc11bd5ca
```

**2. Brief round 1.** One brief per judge, the control planted in each.

```sh
sealed-panel brief runs/announcement --round 1 \
  --artefact examples/announcement/draft_v1.md \
  --control examples/announcement/control.md
```

```
runs/announcement/rounds/r1/brief_j1.md
runs/announcement/rounds/r1/brief_j2.md
```

Each brief names the persona, the reading stance, the facts, the rubric with its anchors, and
two items under random labels. It ends with the JSON shape to reply with.

**3. Get one reply per brief.** In a real run, give each brief, verbatim and nothing else, to a
fresh judge: a new agent context with no tools, or a colleague who has not seen the text. Save
each reply to a file.

To walk through the tool without a model, the example ships a demo script that plays the
judges with fixed scores. Its replies say nothing about the text; never record them in a real
evaluation.

```sh
python examples/announcement/play_judges.py runs/announcement --round 1 --out replies
```

```
replies/r1_j1.json
replies/r1_j2.json
```

With a judge command configured (`[judge] command`, given to `init --config`),
`sealed-panel judge runs/announcement --round 1` replaces this step and the next: it starts one
fresh process per brief, writes the brief to its stdin and records its stdout as the reply,
with the proof that sealed-panel wrote one and read the other. See `examples/runner/`.

You can also play the judge by hand: read `brief_j1.md` and write the JSON it asks for. Labels
are drawn again for every brief, so check them each time
(`grep -A2 '<item label=' runs/announcement/rounds/r1/brief_j1.md`). A reply looks like this,
shortened to one item and one dimension:

```json
{
  "items": {
    "G": {
      "retell": "The build cache is live; enable it on one service before 22 November.",
      "dimensions": {
        "ask": {
          "reasoning": "Action, date and effort are all stated.",
          "quote": "enable it on one service before 22 November",
          "severity": "none",
          "score": 5
        }
      },
      "weakest_point": {
        "text": "The release-train risk is only implied.",
        "dimension": "relevance",
        "quote": "restores the old behaviour for one build"
      }
    }
  }
}
```

**4. Record each reply.** `--agent-id` names the judge context; it must be new for every reply
in the run. With `--output`, the reply is read from a file (or `-` for stdin). When your agent
tool writes a JSONL transcript per judge, use `--transcript` instead: the reply is read there,
the transcript's prompt must contain the whole brief, and the report does not flag the reply as
pasted. A host adapter reads the transcript, the one `[transcript] format` names; a file it does
not recognise is refused, and a judge that used a tool, ran in a forked session or got an input
after its first answer is rejected. An agent that received a brief and never replied is recorded
with `--transcript FILE --void`. A void clears the block an unrecorded agent puts on the round,
but never fills a seat: every judge slot needs a real attempt (a reply, valid or rejected)
before the round can be aggregated, so brief a fresh replacement on the same brief.

```sh
sealed-panel record runs/announcement --round 1 --judge 1 --agent-id judge-a --output replies/r1_j1.json
sealed-panel record runs/announcement --round 1 --judge 2 --agent-id judge-b --output replies/r1_j2.json
```

```
VALID judge 1
VALID judge 2
```

A rejected reply prints `REJECTED` and the reason (a quote not in the item, the control scored
above 2, a missing dimension). Brief a fresh judge on the same brief file and record it under
the same `--judge` number.

**5. Measure what an instrument measures, then aggregate.**

```sh
sealed-panel measure runs/announcement --round 1 --id length \
  --value "$(wc -w < examples/announcement/draft_v1.md | tr -d ' ')"
sealed-panel aggregate runs/announcement --round 1
sealed-panel status runs/announcement
```

`aggregate` writes `runs/announcement/feedback/after_r1.md`: the judges' blocking and material
findings, without their numbers, for the author's next revision. `status` reads the ledger and
prints the decision as JSON, with the settings that differ from the defaults. With `max_rounds`
at 1 it is `CONVERGED` if every median is 5 and the length passed, and `CAP` otherwise.

**6. Seal.** Fresh judges, new agent ids, the same control. With `--sealed`, `--round`
defaults to 1.

```sh
sealed-panel brief runs/announcement --sealed \
  --artefact examples/announcement/draft_v1.md \
  --control examples/announcement/control.md
python examples/announcement/play_judges.py runs/announcement --sealed --out replies
sealed-panel record runs/announcement --sealed --judge 1 --agent-id judge-c --output replies/s1_j1.json
sealed-panel record runs/announcement --sealed --judge 2 --agent-id judge-d --output replies/s1_j2.json
sealed-panel measure runs/announcement --sealed --id length \
  --value "$(wc -w < examples/announcement/draft_v1.md | tr -d ' ')"
sealed-panel aggregate runs/announcement --sealed
sealed-panel report runs/announcement
```

The report starts with the sealed grade, every judge's score per dimension, and the verdict:

```
# Evaluation: Build cache announcement email

Rubric sha256 `0d16bd433b43`, decision **SEALED**, 4 judge contexts, settings that differ from the defaults: spec.judges_per_persona = 2 (default 3); spec.max_rounds = 1 (default 6).

**Grade (sealed panel): ask 5 (5/5); relevance 4 (4/4); evidence 5 (5/5). Verdict: below 5 on em/relevance.** Judge model: not declared.
```

Then come the round table, the open findings, the repeat-test line when the sealed text was
also judged in the loop (a measure of panel-to-panel noise), and a note that replies were
pasted rather than read from transcripts.

## Rubric library

sealed-panel ships eight generic rubric templates (CV, cover letter, pitch, message, essay,
interview answer, plan or design doc, prompt output). `sealed-panel rubrics suggest --kind
email` shows the templates for a kind of text, with when to use each and its dimensions, and
`rubrics use message --out spec.json` writes a spec skeleton whose TODO markers `init` refuses
until they are filled.

After a sealed panel, `sealed-panel learning learn RUN` (the skill runs it; `aggregate` never
does) writes rubric-level candidates to a user-level library inbox: a dimension the sealed
judges disagree on, a dimension where the sealed panel scores the bad control close to a strong
text, or your own disagreement recorded with `sealed-panel feedback`. A person reads each
candidate, sees the change side by side, and runs `rubrics promote` or `rubrics reject`; nothing
changes a template on its own, and a frozen run never changes. Candidates quote the judged
texts, so the user library is private by nature. See [docs/rubrics.md](docs/rubrics.md).

## Using the agent skill

`skill/` holds an agent skill in the open Agent Skills format: `SKILL.md` is the procedure an
agent follows, `judge.md` holds the instructions for each judge, and `spec.example.json` with
`spec-reference.md` describe the spec. Copy the folder into your agent tool's skills
directory, install the package so the `sealed-panel` command is on the agent's path, and ask the
agent to grade a text. Run judges as fresh contexts with no tools, and paste each brief as their
whole prompt.

## Integrations

[docs/integrations.md](docs/integrations.md) covers each in full, and names, for each agent
host, its transcript format, where its transcripts are, how to launch a judge without tools, and
what its adapter refuses.

**Agent hosts, through MCP.** `sealed-panel mcp` serves the commands as ten tools over stdio:
`init`, `brief`, `record`, `judge`, `measure`, `aggregate`, `status`, `report`,
`rubrics_suggest` and `rubrics_use`. Every tool calls the same function as the command, so
every refusal holds. Learning (rubric candidates, your own read of the grade) is not a tool: a
host can answer a confirmation by itself, so it stays on the command line, where a person
decides.

**Per host.** Everything one agent host reads sits in its own folder under `hosts/`, with a
README: a plugin, for hosts that install plugins from git, and a skill folder with its server
configuration, for hosts that read skill folders. The repository is the plugin's marketplace,
and its entry installs the plugin folder alone, at the release tag. The plugin starts the MCP
server with `uvx`, and brings the skill and a judge agent. It works out of the box: it reads
judge transcripts from the host's own folder under your home, and you can change that folder in
the plugin's settings (`/config`). Start the host from a project directory, not from your home
folder:

```
/plugin marketplace add tdrapp/sealed-panel
/plugin install sealed-panel@sealed-panel
```

For hosts that read `.agents/skills/`, copy `hosts/<host>/skills/sealed-panel/` into your
user skill folder and add the server table of that folder's `config.toml` to the host's
configuration; the folder's README says where.

**API pipelines.** Set `[judge] command` to a script that reads the brief on stdin and prints
your model's answer, name its API key in `[judge] env_allow`, and call `judge_round` from
Python or `sealed-panel judge` from a shell. The judge process gets an empty directory and
only `PATH`, `HOME`, `LANG` and the allowed names from the environment.
`examples/runner/judge_template.py` is a template to adapt. Declare the judges' model in
`[judge] model_id`, printed next to the grade: pin a dated model id, never an alias.

## Configuration

The settings live in [`src/sealed_panel/defaults.toml`](src/sealed_panel/defaults.toml): run
defaults, limits, severity caps, quote rules and the transcript format (the text normalisation
and the injection patterns are fixed in code). A spec may override the per-run keys; `init
--config PATH` overrides the rest, within hard bounds, and the effective configuration is
frozen into the run. The brief texts stay in code, because they are the instrument. Every key
and bound is documented in [docs/configuration.md](docs/configuration.md). The CLI is
described in [docs/cli.md](docs/cli.md), the Python API in [docs/api.md](docs/api.md), and
the reasoning behind each rule in [docs/protocol.md](docs/protocol.md).

## Repository structure

```
sealed-panel/
  src/sealed_panel/
    __init__.py          public API
    __main__.py          python -m sealed_panel
    defaults.toml        the settings, with their bounds checked in settings.py
    rubrics/             the built-in rubric templates (JSON)
    cli.py               the sealed-panel command, including `rubrics` and `feedback`
    mcp_server.py        the MCP server (the mcp extra)
    learning/            rubric candidates from sealed runs; the core never imports it
      __init__.py        the subpackage
      learn.py           the two signals after a seal, and the user's own read
      candidates.py      the inbox, its history, promotion and rejection
      location.py        where learning may write: never in a git working tree
      cli.py             the learning commands' handlers
    steps.py             init, aggregate and grade() as the interfaces call them
    runner.py            the judge runner: one process per brief, with its proof
    report.py            findings file, status, report
    result.py            grade.json, the view the report prints, overrides
    aggregate.py         medians, paired gains, noise, findings (computes, writes nothing)
    record.py            store a judge's attempt: a reply, a rejected reply or a void
    measure.py           instrument readings
    reply.py             extract and validate a judge's reply
    seat.py              calibration, replacement and void caps, the seat lock
    brief.py             blind briefs (the brief texts live here)
    run.py               freeze a run and read it back checked; run.json, the salt
    templates.py         templates, suggest, skeletons, where the library lives
    transcript.py        read a judge's transcript
    rubric.py            the field table; validate and hash a spec
    decide.py            the stop rule
    ledger.py            views derived from the run's files
    model.py             the run's records as TypedDicts, and Spec
    text.py              normalisation, quote checks, injection flags
    settings.py          load, merge and bound the settings
    store.py             JSON and text files, round directories, locks
    errors.py            EvalError and the refusals derived from it
    py.typed             typing marker
  tests/                 the behaviour contract (pytest), one file per concern
  tools/
    mutation_check.py    seeded defects the tests must catch
    smoke_mcp.py         the installed MCP server answers initialize (build job)
    complexity_check.py  no function grows past complexity_baseline.json
    complexity_baseline.json  the complexity budget, entry by entry
    check_commit_msg.py  the commit-msg hook: Conventional Commits, subject under 72
    build_hosts.py       writes each host's copy of skill/ (a test keeps them equal)
  skill/
    SKILL.md             the procedure an agent follows (the one source of the skill)
    judge.md             the judge instructions
    spec.example.json    a spec to start from
    spec-reference.md    every spec key
  hosts/                 one folder per agent host, everything that host reads, with a README
    <plugin host>/       the plugin: manifest, .mcp.json (the server, started with uvx),
                         agents/eval-judge.md, skills/sealed-panel/
    <skill host>/        skills/sealed-panel/ and config.toml (the server table)
  plugin folder          marketplace.json alone, at the root, where its host looks for it
  examples/announcement/
    spec.json            the example rubric
    facts.md             the facts the judges may trust
    draft_v1.md          the candidate
    control.md           the deliberately bad version
    play_judges.py       demo judges with fixed scores, for the walk-through only
    README.md            the example explained
  examples/runner/
    judge_template.py    a judge command to adapt to your model (command line or HTTP)
    judge.toml           its [judge] configuration
    library_usage.py     a one-shot sealed grade from Python
    README.md            the runner examples explained
  docs/
    api.md               the stable Python API, with an example a test runs
    configuration.md     every setting and its bounds
    rubrics.md           the rubric library: format, suggest, candidates, promotion
    cli.md               every command and flag
    protocol.md          why each rule exists
    integrations.md      MCP server, plugin, host configuration, API pipelines
    runbook.md           run, release, recovery (yank, interrupted run, dead runner)
    decisions/           dated records of the choices that hold the design
    plans/               a large change starts from a plan here
  .github/
    workflows/ci.yml     lint, types, tests on 3.11 to 3.13 with and without the mcp
                         extra, mutation check, build, actionlint, pip-audit, gitleaks,
                         import contracts, complexity, docstrings
    workflows/release.yml  a tag v* publishes through trusted publishing
    workflows/mutation-nightly.yml  every mutation on the whole suite, each night
    branch-protection.json  required checks for main
    dependabot.yml, CODEOWNERS, PULL_REQUEST_TEMPLATE.md, ISSUE_TEMPLATE/
  pyproject.toml, uv.lock, .pre-commit-config.yaml, .editorconfig, .gitleaks.toml, .gitignore
  README.md, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md, LICENSE, NOTICE
  AGENTS.md              the rules for a coding agent, each with what enforces it
```

## Development

```sh
uv sync --locked --python 3.12
.venv/bin/pre-commit install
.venv/bin/pre-commit run --all-files
.venv/bin/pytest
.venv/bin/python tools/mutation_check.py
```

`pre-commit install` sets up three stages: lint, format, types and a secret scan on commit; a
Conventional Commits check on the message; the test suite on push. CI runs the same checks on
Python 3.11, 3.12 and 3.13, and the tests once more without the `mcp` extra, where the MCP tests
skip. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Upgrading

0.4.0 refuses every run created before it, and so does this version. This version cannot
continue a run created before 0.4.0: start a new run with this version, or finish the old one
with the version that created it. A run created by 0.4.0 continues with this version, its
transcripts read as `agent-jsonl`, unless it froze other transcript field names than the
defaults: finish that one with 0.4.0.

A configuration file that sets `[text]`, `[injection]` or `[library]` is refused, naming the
key: those settings are fixed in code since 0.4.0. One that sets a field name of `[transcript]`
(`role_key` and the others) is refused since 0.5.0, naming each. An installed plugin stays at
its version until the marketplace is refreshed: the host's section of
[docs/integrations.md](docs/integrations.md) gives the commands. Code that imports from the
package: the stable names are in [docs/api.md](docs/api.md), and every name or module that
moved or went is in the 0.4.0 entries marked **Breaking** in [CHANGELOG.md](CHANGELOG.md).

## Limits

The method is not validated against human graders. Judges are models, not the persona; when
your own read and the panel disagree, the rubric is probably missing a dimension, which belongs
in a new run. Judges of one model family also correlate: rotating stances lowers the
correlation and judges from different families lower it more, but the control and the
known-good only catch a judge that does not discriminate, not a blind spot every judge shares.

A verified quote proves the judge saw the text, not that the text supports the score. The
report flags a judge that quotes the same words on every dimension, which is the weakest form
of this. Replacing rejected judges selects the panel: the judges who remain are the ones that
scored the control low and the known-good high. That is the point of calibration, and it can
also shift the panel.
Whether the planted control lifts the candidate by contrast is unmeasured; runs with and
without it would measure it.

The refusals hold for the commands and MCP tools used as documented. The threat model stops at
the run directory: they do not hold against someone with shell access to it or to the transcript
folder, who starts a new run directory, edits the spec and its lock together, edits or deletes
run files, plants a link in a run, or deletes a transcript before aggregating. Pasted replies
(`--output`) carry no proof that the judge received the brief verbatim, or that no other judge
was asked and discarded; the report flags such rounds. The judge runner proves what sealed-panel
wrote and read, not what the judge command did between the two: a command that asks a model
several times and prints the best answer is a re-roll it cannot see, so the command is frozen
into the run and listed next to the grade. What the command reads from the environment is not
frozen: the run keeps a hash of each allowed value, salted with a random value of its own, and
the report flags a round whose attempts ran under different values and a sealed panel that ran
under other values than the loop, but cannot say which model each used, so the shipped example
puts the model in the command and keeps the environment for credentials. The salt sits in the
run directory: it stops a lookup in a table made in advance and a match across runs, not someone
who holds the run directory from guessing a short value, so keep credentials long. `record` and
`judge` calls may overlap: each holds its seat's lock, and the run-wide checks (an agent id or a
reply used twice, a round briefed twice) run under the run's lock (`flock`, advisory, and not
reliable on a network filesystem). Every file and directory sealed-panel creates in a run is
owner-only (0600 and 0700).

A configuration may still change, within bounds and with disclosure in the report header and in
`status`: the reading stances, the judges per persona (2 to 9), the round limit, the control and
known-good limits, the noise floor, the severity caps (tighter only), the quote lengths and
bad-quote share (stricter only: the floors are the defaults), and the transcript format.
The normalisation of texts before they are compared, and the injection patterns, are fixed in
code. Every such value is frozen into the run at `init`.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
