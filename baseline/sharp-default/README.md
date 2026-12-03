# Sharp Default rendering baseline

Captured from the accepted Natural Calibrated renderer before the CFR changes. `manifest.json` records SHA-256 hashes of the 20 original project files, the capture environment, the complete startup settings, and expected Auto (sharp) dimensions. It also records the settings, input hash and expected outputs for each PNG fixture.

Run `tools\python.bat -m unittest -v tests.test_sharp_baseline` from the project root. The input PNGs and expected hashes are fixed. The test compares the current results against those hashes.

The original PNGs are kept outside the public repository. Place any originals you have next to `manifest.json`. Each missing input is reported as a skipped case. All available cases still verify the input SHA-256, and the startup and Auto (sharp) checks run without PNGs.

- Cell IDs are stored as little-endian, row-major int32 bytes. RGB cell colors, active flags and glyph masks use row-major uint8 bytes.
- Text is UTF-8 with LF line endings. The text hash covers the renderer's exact string, including spaces.
- Pixel hashes cover the uncompressed RGB or RGBA bytes after final scaling. The test also checks mode and dimensions.
- The atlas and pixel checks require the recorded Consolas Regular file and FreeType version. On a host without that combination the pixel check skips explicitly. Defaults, Auto (sharp), cell IDs, colors, activity and text have separate checks.

Keep the manifest and fixtures fixed when changing timing, packaging or UI. To approve a future appearance change, compare against this baseline and capture the new result under its own identifier.
