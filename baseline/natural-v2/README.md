# Natural v2

This baseline covers the measured atlas calibration and linear-light opaque
compositor. The cases reuse the immutable inputs and settings in Sharp Default,
while this manifest records separate v2 hashes for IDs, colors, active cells,
text, the atlas and final RGB/RGBA bytes. Exact acceptance uses the recorded
Consolas file and FreeType version. Run `tests.test_natural_v2` under the
development process-tree guard.

The versioned test reads any available originals from `baseline/sharp-default/`.
It reports missing PNGs as skipped cases when the recorded font and FreeType
version are present. The other Natural v2 tests generate their own inputs.

The Sharp Default manifest still describes the historical renderer. Its tests
apply the original cell-color and raster rules to the shared preparation stage.

Opaque rendering uses a calibrated tone response. Existing JSON projects retain
their stored `color_lift`. The default value (0.12) is the calibrated reference.
Values below or above it reduce or increase stroke intensity relative to that
reference in Original, within the RGB range. Glyph selection precedes this
adjustment. Transparent Original keeps the original absolute lift and RGBA
compositing rule. Fixed tints and Gradient keep their existing palette controls.
