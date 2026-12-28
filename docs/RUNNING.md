# Running from a checkout

## Source and MIDI

Use CPython 3.13 with a regular local filesystem. Extract the archive first. A Git checkout, editable install, environment variables, external asset store and native SDK are unnecessary for `compose`. Run commands from the folder containing `pyproject.toml`. Pick short, fresh sibling paths, particularly on Windows. Commands validate the output directory and refuse to overwrite existing files.

```sh
python -B tools/source_python.py --help
python -B tools/source_python.py compose --request examples/piano.json --options examples/options/two-pages.json --midi notes --output ../piano-demo
```

These requests make fresh choices each time. Keep the resulting JSON and output directories private. Use the saved composition for preview so every view refers to the same piece.

The launcher selects this checkout's `src` for one subprocess. It ignores user-site packages. For optional packages use the same interpreter and its active environment. A separately installed CLI needs this checkout's active resource declarations. Run it from the checkout or use `--repository-root` where supported.

| Output | Use |
| --- | --- |
| `request.json`, `options.json`, `resolved.json` | Inspect the original conditions and choices made locally |
| `plan.json`, `selection.json` | Inspect explicit and automatically selected decisions |
| `source.json`, `engraving.json`, `score.mei` | Inspect the full typed score and its initial engraving |
| `views/<id>/` | Inspect each requested projection, with its own layout |
| `preview.mid`, `timing.json` | Optional metrical note preview and exact timing record |
| `composition.json` | Completed source receipt with file hashes |

## Preview on another machine

```sh
python -m pip install -r requirements-render.txt
python -B tools/source_python.py preview --composition ../piano-demo --output ../piano-print
```

Use a platform with compatible native wheels. The producer reads all declared Verovio data files from the installed distribution and validates their membership and digests. Its general rendering path uses outlined Liberation text and the selected music font. Preview runs the complete parent through the existing producer with one worker. `preview.json` lists the final PNGs. Inspect `music/fonts/bravura/render/` for final SVGs and `music/fonts/bravura/raster/` for PNGs on the supplied piano example.

This local preview checks dependency versions and the music resources. It makes no host parity or dataset qualification claim. Its directory cannot be passed to `export` as an accepted run. If wheel data or a required font differs, the command fails. Do not edit the locks to make an incompatible host pass.

## Qualified run and independent verification

The pinned path below requires matching Windows x64 CPython 3.13.9, the exact native binaries, and the `windows-times-20261115` host file digests. No system font files ship here. Use this path only on a host matching all pins. The installed-wheel data and a separately provided content store are alternative inputs to the same verified resource cache. The cache can be reused after readback.

```sh
python -B tools/source_python.py prepare-resources --from-verovio --resource-cache ../music-cache
python -B tools/source_python.py compose --request examples/trio.json --options examples/options/two-pages.json --host-profile windows-times-20261115 --midi ensemble --output ../trio-locked
python -B tools/source_python.py run --host-profile windows-times-20261115 --plan ../trio-locked/plan.json --resource-cache ../music-cache --work-root ../trio-run --workers 1 --timeout-seconds 600
```

Check `../trio-run/run_result.json`. The supplied example expects one accepted parent. The export and reader commands below use absolute paths. In PowerShell, run these lines from the same checkout.

```powershell
$parent = (Get-Item ..).FullName
python -B tools/source_python.py export --run-root "$parent/trio-run" --output "$parent/trio-package" --storage directory --max-payload-bytes 268435456
python -B tools/source_python.py verify-package --package "$parent/trio-package"
```

The full reader opens the exported bytes and decodes the arrays. `--metadata-only` omits array decoding. The example has two clean pages and six staff masks. It requests no captured children. The reader does not need the run directory, original cache or Verovio. Keep the package together.

## Troubleshooting

- **File exists** — select a fresh output directory. Inspect the previous attempt before starting another.
- **Wrong Python or imports** — check `python --version` and `python -m pip --version`. The preview requires all packages in [requirements-render.txt](../requirements-render.txt).
- **Rejected conditions** — use `support --request <request> --explain`. Selection, musical feasibility and physical page fit are distinct checks. A source can succeed while a page fails.
- **Toolchain mismatch** — compare the locked environment with the actual system. Source composition and preview can be used independently. They cannot certify a mismatched host.
