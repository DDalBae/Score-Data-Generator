# Score Data Generator

**English** · [한국어](README.ko.md)

**Generate sheet music, MIDI, and note-level ground truth from one score.**

Score Data Generator is a rule-based Python toolkit. Describe an ensemble, meter, and length in JSON, then explore the music as a full score, individual parts, or guitar tablature. For optical music recognition (OMR) datasets, you can trace a printed notehead back to its voice, pitch, and onset.

**Developer preview** · CPython 3.13 · Music engraving by [Verovio](THIRD_PARTY_NOTICES.md)

[Quick start](#quick-start) · [One piece, two notations](#one-piece-two-notations) · [Request guide](#request-guide) · [Output files](#output-files) · [Datasets](#datasets) · [Current limitations](#current-limitations)

| Solo piano · 3/4 | Two B♭ clarinets and cello · 4/4 |
| :---: | :---: |
| [![Eight bars of piano music alternating chordal accompaniment with moving inner voices.](docs/images/piano.png)](docs/images/piano.png) | [![Eight-bar trio score with staggered rhythms and tuplets across three parts.](docs/images/trio.png)](docs/images/trio.png) |
| The short chords in bar 1 break into separate notes in bar 2. In bar 3 the accompaniment comes in first. | Compare the second clarinet’s quintuplet in bar 2 with the staggered triplets in bar 7. |

Select an image to open the original page. These examples come from a development build. The commands below generate new music from the example requests.

## Quick start

Run the commands from the directory containing `pyproject.toml` with CPython 3.13. On Windows you can use `py -3.13` in place of `python`. Choose a **new output path outside the project** for each run.

### 1. Compose and hear eight bars of piano music

Composition and MIDI export use only the Python standard library.

```sh
python -B tools/source_python.py compose --request examples/piano.json --options examples/options/two-pages.json --midi notes --output ../piano-demo
```

Play `../piano-demo/preview.mid` or open `score.mei` in a viewer that supports the Music Encoding Initiative (MEI) format.

> **Why are there more written notes than MIDI attacks?**
>
> In a previous piano run, we counted **177 written notes** (including each pitch in a chord) and **176 attacks**. One note tied from bar 4 into bar 5. The page needed two noteheads and playback needed only one attack. The examples make fresh musical choices on each run, so your counts may differ.

### 2. Render PNG pages

On a platform with compatible wheels, install the optional rendering dependencies once. Use the same interpreter for both commands.

```sh
python -m pip install -r requirements-render.txt
python -B tools/source_python.py preview --composition ../piano-demo --output ../piano-print
```

The `png` array in `../piano-print/preview.json` lists the relative path of each page.

## One piece, two notations

| Guitar in standard notation · 6/8 | The same piece in six-line TAB |
| :---: | :---: |
| [![Two guitar voices in standard notation with a B minor chord diagram.](docs/images/guitar.png)](docs/images/guitar.png) | [![The same guitar passage in tablature with strings and fret numbers.](docs/images/guitar-tab.png)](docs/images/guitar-tab.png) |

Follow the upper slur in bar 3 and the lower slur in bar 6. The staff shows pitch, while TAB shows the string and fret for each note. The two views share the same notes and timing and can use different line breaks.

```sh
python -B tools/source_python.py compose --request examples/guitar.json --options examples/options/guitar.json --midi ensemble --output ../guitar-demo
```

Compare `../guitar-demo/score.mei` with `../guitar-demo/views/tab_001/score.mei`. This example uses `--midi ensemble` to play both voices of a single guitar together.

## Request guide

Copy a request from `examples/` and edit the musical conditions. The collection also covers string quartet, wind quintet, marimba, band, and wordless voice with piano.

| Goal | Fields | What to expect |
| --- | --- | --- |
| Choose instruments | `family`, `instrument`, `parts` | Instruments have distinct ranges, transpositions, techniques, and score views. |
| Set length and meter | `body_measures`, `meter`, `quarter_bpm` | `[3, 4]` means 3/4 time. Tempo is measured in quarter notes per minute. |
| Shape the phrases | `difficulty`, `phrase_form`, `development_scope` | Supported ensembles can transform earlier material or develop voices independently. |
| Choose a musical starting point | `composition_strategy`, `selection_mode` | Start from harmony, melodic lines, or pitch collections and sample eligible choices. |
| Plan the printed score | `primary_pages`, `all_parts` | The score and individual parts can have separate line breaks. |

`context_weighted` uses musical preferences. `free` omits those preference costs for an eligible decision. `mixed` switches between the two by episode. All three respect range, duration, and ties. A free choice at one step does not imply a uniform distribution over complete pieces.

Use `support --explain` to inspect the requested combination before composition. Note allocation and page layout are checked later.

```sh
python -B tools/source_python.py support --explain --request examples/quintet-independent.json
```

## Output files

| File | What to inspect |
| --- | --- |
| `source.json` | Measures, voices, notes, rests, exact onsets and durations, and relations such as ties |
| `engraving.json`, `score.mei` | Display decisions and notation for the main view |
| `views/<id>/` | Additional views such as parts or guitar TAB |
| `preview.mid`, `timing.json` | Optional MIDI and the link from source notes to playback times |
| `composition.json` | Completion status, available views, and file integrity information |

## Datasets

For labeled pages, follow the [qualified generation and verification guide](docs/RUNNING.md#qualified-run-and-independent-verification) to run `run` → `export` → `verify-package`. Use `preview` for visual inspection.

Once all required views pass, the dataset workflow records coordinate transforms between the clean pages and their derived images. A separate process can check the exported package, including source links, printed symbols, images, and masks. The `--metadata-only` option skips decoding image and mask arrays.

| Mask | What it describes |
| --- | --- |
| `amodal_staff_coverage` | Staff line coverage per pixel, including segments hidden by notation |
| `overlap_ignore` | Regions where staff lines intersect other marks |
| `sampling_valid_mask` | Pixels that map to valid locations in the source image |

## Current limitations

- **Variety** — Pieces can share contours and accompaniment patterns. Difficulty controls generation and has not been calibrated against human performance grades.
- **Combinations and layout** — Each ensemble supports a specific set of meters, techniques, and views. A valid composition can still exceed its page budget. Dense scores with many parts can take longer to generate and verify.
- **Playback** — MIDI is useful for checking pitch and timing. Support for ornament realization, articulation, pedal resonance, and expressive playing is limited.
- **Portability** — The public preview was checked locally on Windows x64 with CPython 3.13.9. The dataset workflow also checks binaries and fonts. Other machines and operating systems remain unverified.

## Documentation and licensing

[Running locally](docs/RUNNING.md) · [Architecture](docs/ARCHITECTURE.md) · [Verification scope](docs/PIPELINE_PROGRESS.md) · [Contributing](CONTRIBUTING.md)

Engraving uses Verovio 6.2.1 (GNU LGPLv3), installed separately. The project’s own materials do not yet have an open-source license. See [project rights](LICENSE.md) and [third-party notices](THIRD_PARTY_NOTICES.md).
