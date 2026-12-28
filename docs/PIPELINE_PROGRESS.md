# Public preview scope

## 0.1.0a3

The English and Korean quick starts use the same commands. The gallery contains four original development pages. Each example makes new choices locally, so the screenshots and the counts below illustrate individual runs.

In the public checkout on Windows x64 with CPython 3.13.9, all 263 portable tests passed. They cover the 16 automatic examples, explicit template handling, musical contracts, and links between the two guides. The independent wind quintet passed the selection explanation. All four explicit templates compiled into single-parent plans. These are planning checks.

| Local command | Written notes | MIDI attacks | Views checked |
| --- | ---: | ---: | --- |
| Piano | 184 | 183 | Full score and two rendered pages |
| Guitar | 92 | 79 | Staff and six-line TAB in MEI |

Both compositions ran with site packages disabled. Their typed scores and engraving plans round-tripped, the saved file hashes matched, and the MIDI reader checked note timing. The two guitar views matched on events, measures, relations, and tempo controls. The piano preview passed the installed-wheel quality checks.

This update did not run a new locked dataset export, a full historical regression, or a test on another machine. Keep local output directories private. See [running locally](RUNNING.md) for the separate requirements of dataset generation.

## 0.1.0a2

The following observations describe the previous fixed examples.

The public checkout passed 179 tests on Windows x64 with CPython 3.13.9. The [example index](../examples/README.md) includes 16 automatic requests and five advanced inputs. We checked selection and explanation for the automatic inputs and parsed the advanced requests.

The four documented compositions below ran with Python site packages disabled. Each command read back the typed score, engraving plan and MIDI timing. We checked the saved file hashes.

| Request | Written note leaves | MIDI attacks | MEI views |
| --- | ---: | ---: | --- |
| [Piano D3](../examples/piano.json) | 177 | 176 | Full score |
| [Piano D4](../examples/piano-d4.json) | 242 | 241 | Full score |
| [Flute, clarinet and cello](../examples/trio.json) | 194 | 171 | Full score |
| [Guitar](../examples/guitar.json) | 102 | 102 | Staff and TAB |

A tie can connect several written notes to one attack. In the D3 piano example, one note continues from bar four into bar five. The guitar command now uses the ensemble MIDI scope for the two independent voices. Its standard and TAB views refer to the same sounding events.

The [piano walkthrough](../README.md#quick-start) also passed the installed-wheel preview. We checked both PNG pages and their source binding. The evolving piano and independent quintet examples were checked through selection and explanation only in this checkout.

The local preview does not qualify an exported dataset. We did not rerun the locked package workflow, the full development suite or cross-platform checks for this update. Human playability, musical quality and exact ink overlap have no computed score. Generated files stay outside the repository.

## Earlier 0.1.0a1 checks

These observations refer to the previous public source and examples.

| Area | Checked locally | Limit |
| --- | --- | --- |
| Request selection | All 14 automatic requests resolve and explain their choices. All five advanced inputs pass their respective input parsers. | Selection alone cannot predict page fit. |
| Score, MEI and MIDI | Two piano settings, flute/clarinet/cello and guitar were composed from the public requests with native packages disabled. All four MIDI files matched prior local reference bytes. | MIDI previews express synthetic timing. |
| Score views | The guitar generates separate full-score and TAB documents. The musical fields matched the prior local scores for all four inputs. | The plan identity reflects the public resource profile. |
| Resource preparation | The installed Verovio wheel supplied 2,656 verified entries backed by 2,632 distinct digests. | Upstream package or resource changes need separate verification. |
| Standalone preview | The extracted checkout composed the piano example and printed two pages matching the prior local reference bytes in a separate directory with spaces and non-ASCII characters. | The extraction ran on the same Windows machine. |
| Locked generation | A Windows x64 CPython 3.13.9 run rendered the trio, matching both original pages. A separate reader validated the exported two-page package with six staff masks. | This run requested no image children. No cross-host parity claim. |
| Coverage | The included tests exercise public input, owner selection, JSON, typed score, beat-repeat semantics and the documented command inputs. | A complete historical regression and independent tests on other operating systems remain deferred. |
