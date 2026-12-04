# Public Synthetic Rendering Baseline

Self-contained, lossless synthetic PNG fixtures committed in the repository so CI and external contributors can verify the Sharp Default, Natural v2, and WebGPU parity rendering pipelines without the private historical PNGs or any third-party font binaries.

Run `tools\python.bat -m unittest -v tests.test_sharp_baseline tests.test_natural_v2` from the project root.

- **Always executed on every host (0 skips):**
  - `PublicSyntheticSharpBaseline.test_cells_and_text` verifies grid shape, cell IDs (`ids_i32le`), cell colors (`colors_u8`), activity flags (`active_u8`), and UTF-8 ASCII text (`txt_utf8`) for `HistoricalRenderer`.
  - `NaturalV2.test_public_synthetic_pipeline_portable` exercises the full Natural v2 pipeline (`TonePlan`, `LinearRaster`, `Renderer.cells`, `Renderer.text`, `Renderer.render`) using a deterministic pure-NumPy synthetic glyph atlas (`portable_glyph_atlas`) that is independent of OS fonts and FreeType versions.
  - `WebGPUParity.test_public_synthetic_pixels_ascii_and_fit` (when WebGPU is available) verifies CPU-vs-WebGPU export and preview parity plus text output on every host.
- **Exact font/FreeType checks:**
  - `PublicSyntheticSharpBaseline.test_calibrated_atlas_and_pixels` and `NaturalV2.test_public_synthetic_baseline` additionally verify exact `atlas_u8` and `pixels_u8` hashes when the recorded `consola.ttf` (`cf00b507...`) and FreeType `2.14.3` are present.

This baseline complements — and does not modify or replace — `baseline/sharp-default/` and `baseline/natural-v2/`. Keep all fixtures and `manifest.json` hashes fixed when changing timing, packaging, or UI.
