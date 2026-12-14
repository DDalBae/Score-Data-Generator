# Third-party notices

## Music engraving by Verovio

Score Data Generator uses **Verovio 6.2.1**, developed by the Verovio contributors and licensed under the GNU Lesser General Public License version 3. See the [Verovio licensing guide](https://book.verovio.org/introduction/licensing.html), [versioned source](https://github.com/rism-digital/verovio/tree/version-6.2.1) and [Python distribution](https://pypi.org/project/verovio/6.2.1/).

Read the [GNU LGPL version 3](docs/licenses/LGPL-3.0.txt) together with the [GNU GPL version 3](docs/licenses/GPL-3.0.txt). Both texts are copied verbatim from the installed Verovio distribution. These terms apply to Verovio. The project's own rights notice is [here](LICENSE.md).

The renderer imports the separately installed Python package at runtime. MEI is passed to its toolkit for engraving. Score Data Generator then processes the returned SVG. This source archive contains resource identifiers, digests, package requirements and example requests. It includes no Verovio implementation, wheels, embedded font payloads or system font files.

## Fonts and generated files

The [Verovio font inventory](https://github.com/rism-digital/verovio/blob/version-6.2.1/fonts/README.md) lists Bravura, Gootville, Leipzig, Leland, Petaluma and Liberation under the [SIL Open Font License](https://openfontlicense.org/open-font-license-official-text/). Our rendering profile selects Bravura, Gootville or Leland for notation and Liberation for Latin text.

The commands can generate rasterized pages and MIDI previews locally. See the [OFL FAQ, section 1.1](https://openfontlicense.org/ofl-faq/) on artwork. A font file, an embedded web font, an extractable glyph collection and a rendered page can involve different distribution conditions. Confirm rights to the underlying music and any supplied text separately.

## Other components

| Component | Role | Local metadata or notice |
| --- | --- | --- |
| resvg-py 0.3.2 | SVG rasterization | [MIT notice for the Python binding](docs/licenses/resvg-py-MIT.txt). Review the native dependency chain separately for a binary release. |
| Pillow 11.3.0, NumPy 2.3.4 | Image decoding and arrays | MIT-CMU and NumPy distribution notices |
| svgpathtools 1.7.2, fonttools 4.60.1, Brotli 1.2.0 | Geometry and text outlines | MIT in installed package metadata |
| pytest | Development checks | MIT |

## Distribution scope

See [render requirements](requirements-render.txt) and the [resource inventory](assets/ASSET_LOCK.json). The host lock records expected file names and digests. Microsoft Times files are external. Inventory labels, including historical license identifiers, are used for resource provenance. Apply the terms shipped with each dependency. This preview relies on LGPLv3 for Verovio and makes no claim about later versions of that license.

Before shipping a bundled installer, container, wheel set or a modified library, review licensing again for that exact build. Address notices, license texts, corresponding source obligations, replacement or relinking with a compatible library, and rights to modify and debug library changes. Recheck transitive licenses and any packaged fonts. The strict verification profile pins binary digests for reproducibility. It does not establish whether a future bundle complies with LGPLv3 section 4.
