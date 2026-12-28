# Example requests

Start in the project root. Replace each output path with an unused directory outside this checkout. The launcher runs from this root, even if called from another working directory.

## Select one piece

| Automatic request | What to inspect |
| --- | --- |
| [Piano](piano.json) · [D4](piano-d4.json) | 3/4 piano at two difficulty levels, with fresh music on each run |
| [Trio](trio.json) | Flute, B-flat clarinet and cello, with changing pitch fields |
| [Trio with parts](trio-parts.json) | Per-player projections from a shared clock |
| [Guitar](guitar.json) | Standard score and TAB with shared sounding pitches |
| [Solo](solo.json) · [Marimba](marimba.json) | Small requests with automatic musical decisions |
| [String quartet](quartet.json) · [Wind quintet](woodwind-quintet.json) | Full score and original parts |
| [Band](band.json) · [Chamber score](chamber.json) | Mixed instruments and independent roles |
| [Voice and piano](voice-and-piano.json) · [SATB](satb.json) | Wordless vocal parts, grand staff and compact choir layout |
| [Lead sheet](lead-sheet.json) | Melodic line with a timed harmonic context |
| [Evolving piano](piano-evolving.json) | Sixteen bars of 3/4 with a common-chord pivot and a handoff between voices |
| [Independent wind quintet](quintet-independent.json) | A line-first score with independent development across parts |

All 16 requests use `shared-music-request`. Start with [solo.json](solo.json) for a small editable input. The examples leave random inputs to the local planner. Each invocation may choose different music. Keep your resolved request and output files private. For a repeatable comparison, reuse the locally resolved inputs. Use `support` to inspect which choices are locked before generating events.

```sh
python -B tools/source_python.py support --explain --request examples/solo.json
python -B tools/source_python.py compose --request examples/solo.json --output ../solo-demo
```

## Compose with explicit layout and MIDI options

```sh
python -B tools/source_python.py compose --request examples/piano.json --options examples/options/two-pages.json --midi notes --output ../piano-demo
python -B tools/source_python.py compose --request examples/piano-d4.json --options examples/options/two-pages.json --midi notes --output ../piano-d4
python -B tools/source_python.py compose --request examples/trio.json --options examples/options/two-pages.json --midi ensemble --output ../trio-demo
python -B tools/source_python.py compose --request examples/guitar.json --options examples/options/guitar.json --midi ensemble --output ../guitar-demo
```

[Two-page options](options/two-pages.json) set the primary layout candidates. [Guitar options](options/guitar.json) explicitly assign two pages to `tab_001` and supply the view-specific break candidates. The guitar files include `score.mei` and `views/tab_001/score.mei`. A native layout can select a later candidate. Use the final per-view MEI under the rendered folder to inspect that choice.

The MIDI flag selects a specific performance scope. Use `ensemble` for this guitar request. Its two voices have separate rhythmic activity and the staff and TAB share one performance. Omit it for notation alone. A refused MIDI scope does not authorize approximating an unresolved performance. See [the output guide](../README.md#output-files) for the files produced by each run.

## Advanced inputs

[Kit and rhythmic handoff](advanced/kit.json), [piano fingering](advanced/fingering.json), [modulation](advanced/modulation.json) and [instrument changes](advanced/instrument-change.json) use the explicit `sdg_generation_request` schema. Use `plan --example-template` for these four templates. The switch fills omitted random inputs locally before normal validation and preserves explicit choices. Save the resulting plan outside your checkout. A regular `plan` invocation still requires fully specified values.

```sh
python -B tools/source_python.py plan --example-template --request examples/advanced/kit.json --output ../kit-plan.json
```

[Harmony chart](advanced/harmony-chart.json) is an eventless `sdg_harmony_chart`. Use `render-harmony-chart` with the [verified cache](../docs/RUNNING.md) on a matching locked host. A chord chart alone does not define note attacks or a complete MIDI performance.
