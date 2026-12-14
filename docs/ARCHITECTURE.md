# From request to printed score

1. **Selection** — [automatic music](../src/score_data_generator/planning/automatic_music.py) resolves a seed and explicit constraints. Musical and presentation decisions have separate ownership.
2. **Composition** — [compose_general](../src/score_data_generator/composition/general.py) produces a typed score and engraving plan. Exact time, written and sounding pitch, tie continuity and instrument resources belong to the source graph.
3. **Projection** — [view projection](../src/score_data_generator/execution/score_view_products.py) preserves source identities for parts and TAB. [MEI](../src/score_data_generator/mei/general.py) carries the selected notation into the engraver.
4. **Printing** — [FactoryProducer](../src/score_data_generator/execution/factory_worker.py) and the [renderer](../src/score_data_generator/rendering/active_engine.py) share resource verification, page fitting, finalization, staff geometry and symbol checks. All required clean views must pass before capture.
5. **Packaging** — [export](../src/score_data_generator/dataset/exporter.py) preserves the parent and its views. The [reader](../src/score_data_generator/dataset/reader.py) checks the package from its own bytes. A producer receipt alone cannot establish independent verification.

## Contracts

| Boundary | Accepted shape |
| --- | --- |
| Automatic request | `shared-music-request` |
| Explicit batch | `sdg_generation_request` |
| Plan | `sdg_factory_plan` |
| Typed score | `sdg_semantic_score`, revision 1 |
| Dataset | `sdg_portable_dataset` |

Keep the request and layout options with the implementation and resource profile used for generation. A resource change can change the plan ID even if the score's musical events are unchanged. Readers validate current contracts. No migration of older runs is implied.

## Data boundaries

The repository ships resource inventories and the pinned host definition. The application can use Verovio's installed data without downloading resources or entering an external content store. Generated runs and their ledgers live outside the source tree. Operators may protect additional directories by setting `SDG_PROTECTED_ROOTS` to absolute paths separated by the platform path separator. Use trusted local files and a dedicated output directory. Filesystem checks and read-boundary assertions do not sandbox arbitrary code.
