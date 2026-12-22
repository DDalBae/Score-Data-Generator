# Score Data Generator

**Generate a piece of music, print it in several forms, and trace each printed note back to its source.**

[Quick start](#quick-start) · [Request guide](#request-guide) · [Output files](#output-files) · [Datasets](#datasets) · [Current limitations](#current-limitations)

Score Data Generator is a rule-based Python toolkit for creating synthetic sheet music and aligned ground truth for optical music recognition (OMR). A JSON request describes the music. The generator writes a structured score, projects it into the requested forms of notation, and can render pages with labels and staff masks.

A note tied across a barline illustrates why the distinction matters. A score reader needs both written notes, a MIDI player needs one attack, and an image dataset needs the position of each printed notehead. This project keeps those representations linked by ID.

**Developer preview · 0.1.0a2 · CPython 3.13**

Music engraving by [Verovio 6.2.1](https://book.verovio.org/introduction/licensing.html) (GNU LGPLv3), installed separately. [Third-party notices](THIRD_PARTY_NOTICES.md) · [Project rights](LICENSE.md)

## What you can do

| Goal | Starting point | Result |
| --- | --- | --- |
| Inspect a piece before printing | `compose` | Timed notes, rests, chords and relations in JSON, plus MEI notation |
| Hear the timing | `compose --midi …` | A MIDI file and a record of how source notes map to performed time |
| Compare two notations of one performance | [Guitar request](examples/guitar.json) | Staff notation and six-line TAB with separate page layouts |
| Study a score and its parts | [Trio with parts](examples/trio-parts.json) | Views of the same ensemble with source references and instrument transposition |
| Check the printed result | `preview` | Local PNG pages and a list of their paths |
| Build an annotated dataset | `run` → `export` → `verify-package` | A portable package with semantic data, page geometry, images and masks |

The source and MIDI workflow runs with the Python standard library. Printing adds native dependencies. Verified dataset generation has stricter host requirements.

## Quick start

Extract the source archive and open a terminal in the directory containing `pyproject.toml`. Use CPython 3.13. On Windows, `py -3.13` can replace `python`. The launcher selects the local `src` directory for the process. You do not need Git, an editable install or a separate asset store for composition.

Choose a **new output path outside the project** for each run. The commands below create sibling directories. Existing outputs are protected.

### 1. Compose eight bars of piano music

```sh
python -B tools/source_python.py compose --request examples/piano.json --options examples/options/two-pages.json --midi notes --output ../piano-demo
```

Open `../piano-demo/score.mei` in a viewer that supports the Music Encoding Initiative (MEI) format, or play `../piano-demo/preview.mid`. A completed composition writes `composition.json` with status `SOURCE_AND_MEI`. The command makes no native engraving calls.

### 2. Follow a tie from notation to sound

Run this Python snippet from the same project directory after step 1.

```python
import json
from pathlib import Path

root = Path("../piano-demo")
score = json.loads((root / "source.json").read_text(encoding="utf-8"))
timing = json.loads((root / "timing.json").read_text(encoding="utf-8"))

events = {event["event_id"]: event for event in score["events"]}
tie = next(r for r in score["relations"] if r["kind"] == "tie")
print([events[key]["measure_index"] for key in tie["event_ids"]])
print(sum(len(event["notes"]) for event in events.values()), len(timing["notes"]))
```

For the supplied piano request the output is `[4, 5]` and `177 176`. A note in bar 4 continues into bar 5 without a second attack. The example counts pitches inside chords separately. Its numbers apply to this input and revision.

### 3. Render the pages

With an environment that provides compatible wheels, install the optional dependencies once. Use the same Python interpreter for both commands.

```sh
python -m pip install -r requirements-render.txt
python -B tools/source_python.py preview --composition ../piano-demo --output ../piano-print
```

Open `../piano-print/preview.json`. Its `png` array lists paths relative to `piano-print`. The first piano page is `music/fonts/bravura/raster/page_001.png`. The preview checks the saved inputs, renders all requested views and verifies the resulting source against the composition. The completion file is written only after those checks pass.

## Request guide

Start with a copy of [`examples/solo.json`](examples/solo.json). It fixes the instrument family, length, difficulty and seed while leaving the exact instrument and other musical choices to the planner.

```json
{
  "body_measures": 8,
  "difficulty": "D3",
  "family": "solo_pitched_wind_brass",
  "policy_id": "shared-music-request",
  "root_seed": 8229455964951299531
}
```

Inspect the selected conditions without composing or rendering the piece.

```sh
python -B tools/source_python.py support --explain --request examples/solo.json
```

`VALIDATED_SELECTIONS_ONLY` means the planner can resolve these conditions. Musical feasibility and printable layout are checked later.

| Field | What it controls |
| --- | --- |
| `root_seed` | Integer from 0 through 2⁶³ − 1. Omit it or use `"auto"` to draw a seed for that invocation. |
| `family`, `instrument`, `parts` | Instrument capabilities, roles and available score views. An explicit combination must be supported. |
| `body_measures`, `meter`, `quarter_bpm` | Body length, meter such as `[3, 4]`, and quarter-note tempo. Accepted combinations depend on the route. |
| `difficulty` | A generation profile from D1 to D5 where supported. It shapes musical decisions before note generation. |
| `composition_strategy` | Where planning starts. Available strategies include functional harmony, melodic lines, changing pitch collections and a sequence of sections. |
| `selection_mode` | How eligible choices are sampled at decisions that use this setting. |
| `phrase_form` | Set the form when supported. `"evolving"` lets eligible phrases refer to earlier material and vary their lengths. |
| `development_scope` | On eligible routes, use `"independent"` for distinct voice activity or `"shared"` for coordinated development. |
| `primary_pages`, `all_parts` | Main document length and whether to request individual parts. Separate layout options can specify breaks for each view. |

**Randomness and constraints.** `context_weighted` applies musical preferences to eligible choices. `free` omits those preference costs for the applicable draw. `mixed` chooses between the two by episode. All three retain hard constraints such as range, duration and ties. A free draw does not imply a uniform distribution over complete scores.

**Reproducibility.** Save the request, layout options, code revision and resource profile. The resolved integer is in `resolved.json` under `request.root_seed`. Put that value into the original request before replaying an automatic seed. Separate invocations with `"auto"` can choose different seeds. Some JSON editors round integers above 2⁵³ − 1.

## Working with different instruments

### Trace a phrase across voices

Try the [16-bar piano request](examples/piano-evolving.json) to inspect an evolving form with a common-chord pivot. The [wind quintet request](examples/quintet-independent.json) uses independent voice development. Both examples expose their planning decisions before you commit to a full composition.

```sh
python -B tools/source_python.py support --explain --request examples/piano-evolving.json
python -B tools/source_python.py support --explain --request examples/quintet-independent.json
```

To compare the parts after composition, group the events in `source.json` by `voice_id` and `measure_index`. Look for a rest at the start of one voice while a second voice sustains a note. Follow the tie relations before counting new attacks.

### Compare two piano settings

```sh
python -B tools/source_python.py compose --request examples/piano-d4.json --options examples/options/two-pages.json --midi notes --output ../piano-d4
```

The [D3](examples/piano.json) and [D4](examples/piano-d4.json) inputs share a seed, 3/4 meter and eight bars. D4 also enables adaptive staff spacing. Compare the voices and attacks in `source.json` and `timing.json` before attributing a visual difference to musical density.

### Inspect transposition and TAB

```sh
python -B tools/source_python.py compose --request examples/trio.json --options examples/options/two-pages.json --midi ensemble --output ../trio-demo
python -B tools/source_python.py compose --request examples/guitar.json --options examples/options/guitar.json --midi ensemble --output ../guitar-demo
```

- **Trio** — The flute, B-flat clarinet and cello share a timeline. Compare `written_pitch` with `sounding_midi` on a clarinet note. This request asks for a full score. [`trio-parts.json`](examples/trio-parts.json) also requests the parts.
- **Guitar** — Open `score.mei` and `views/tab_001/score.mei` from the guitar output. The [layout options](examples/options/guitar.json) let the two views break systems independently. Both describe one performance. Use `--midi ensemble` for this two-voice guitar example. This mode can play the timed notes of a single instrument and preserves the source timing across voices. It leaves ornaments unrealized.

The [example index](examples/README.md) also covers string quartet, wind quintet, marimba, band, chamber ensemble, wordless voice with piano, SATB and lead sheet. The advanced requests use separate commands for explicit generation plans and harmony-only charts.

## Output files

| Location | What to examine |
| --- | --- |
| `request.json`, `options.json` | The input conditions and layout choices supplied by the caller |
| `resolved.json`, `selection.json` | Automatic decisions and the concrete request |
| `plan.json` | The plan, required views, budgets and resource binding |
| `source.json` | Measures, parts, voices, events, individual notes, controls and relations |
| `engraving.json`, `score.mei` | The engraving plan and initial notation for the primary view |
| `views/<id>/` | Projected source, engraving plan and MEI for another requested view |
| `preview.mid`, `timing.json` | Optional MIDI performance and exact timing links |
| `composition.json` | Completed composition, view list and file hashes |

The piano example stores onset and duration as fractions of a whole note. A chord is one event with multiple notes. A rest occupies time. A tie joins written notes across events. A view can change spelling, display staff or page breaks while retaining links to the underlying musical material.

## Datasets

For aligned labels, use the [qualified generation and export instructions](docs/RUNNING.md#qualified-run-and-independent-verification). A local `preview` directory cannot be used as an accepted dataset run.

1. Prepare a verified resource cache and compose a plan for the pinned host.
2. Run the plan. All required views of a piece must pass before any requested capture variants are made.
3. Export the accepted parent with its views. The package records the final page geometry, source links and coordinate transforms.
4. Run `verify-package` on the exported bytes in a fresh process. Full verification decodes the images and masks. `--metadata-only` omits array decoding.

| Staff mask | Meaning |
| --- | --- |
| `amodal_staff_coverage` | Antialiased coverage of the staff lines, including portions hidden by other notation |
| `overlap_ignore` | Pixels where staff and non-staff marks overlap |
| `sampling_valid_mask` | Pixels inside the valid source sampling domain |

The [architecture guide](docs/ARCHITECTURE.md) maps each stage to the Python modules that implement it.

## Current limitations

- **Instrument combinations.** Available techniques, meters, page budgets and MIDI modes depend on the chosen family. Some valid requests have no feasible musical realization or no acceptable layout within the supplied candidates.
- **Musical variety.** Different seeds can still produce similar contours, textures or phrase shapes. The generator does not guarantee a unique piece per seed. Difficulty profiles have not been calibrated against human performance grades.
- **Playback.** MIDI represents selected pitches and timing. Expressive dynamics, articulation, fingering, resonance and instrumental technique are not fully simulated. A chord-symbol chart alone cannot supply a complete performance.
- **Layout and cost.** Dense passages and multiple views can make search, engraving and verification slow. A layout can fail even after composition succeeds. Geometric checks do not establish flawless ink separation or human readability.
- **Portability.** Local verification used Windows x64 and CPython 3.13.9. The qualified dataset path checks exact binary and font digests. Other physical machines, Linux and macOS have not been independently verified for this release.
- **Scope.** Current input and package contracts are supported. Earlier formats may be rejected. This project generates scores and ground truth. It does not read scanned scores, train models or measure recognition accuracy.

One Windows run of the eight-bar piano example took about **28 seconds to compose with MIDI** and **67 seconds to render the two-page preview**. These are separate measurements on one machine. Input, hardware and cache state affect the timings. See [local verification and limits](docs/PIPELINE_PROGRESS.md).

## Troubleshooting

| Symptom | First check |
| --- | --- |
| A command refuses the output path | Pick a new sibling directory. A failed attempt may leave partial files. |
| A request is rejected | Inspect `support --explain`, the explicit fields and the first error. Preserve the original seed when reporting it. |
| PNG rendering fails | Check the Python environment, locked wheel versions and resources. Look for the completion receipt before using partial output. |
| A dataset run rejects the host | Compare the actual host with [the pinned profile](docs/RUNNING.md). Editing hashes would invalidate the comparison. |

## Development and licensing

Run `python -B tools/source_python.py --help` for the command list. See [contributing](CONTRIBUTING.md) for the focused tests and [validation scope](docs/PIPELINE_PROGRESS.md) for the checks completed locally.

The project is a developer preview. No open-source license has been selected for the project's own materials. See [project rights](LICENSE.md) and [third-party notices](THIRD_PARTY_NOTICES.md), including the GNU LGPLv3 and GPLv3 texts for Verovio.
