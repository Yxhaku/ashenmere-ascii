# Ashenmere ASCII

Ashenmere ASCII converts local images, GIFs and video to ASCII in a Qt Quick desktop app. Keep changes scoped to the requested behavior. Preserve existing export formats, project JSON compatibility and the local workflow.

- Preserve Natural Calibrated and the Auto (sharp) startup and reset behavior. Change rendering, timing, audio, encoder quality or GPU behavior only when the task explicitly calls for it.
- Keep the Sharp Default fixtures and expected hashes in `baseline/sharp-default/` fixed. Run `.\tools\python.bat -m unittest -v tests.test_sharp_baseline` for rendering or default-setting changes. Exact pixel acceptance requires the recorded font and FreeType version. Review any skips before reporting results.
- Keep application code in `src/ashenmere_ascii/`, tests in `tests/`, history and instructions in `docs/`, and diagnostics and build support in `tools/`. Keep generated Windows releases in `dist/` and local environments, caches and logs in `.runtime/`.
- Launch the current source with `START.bat`. Use the existing isolated `.runtime/app`, `.runtime/build` and `.runtime/gpu` environments. Install additional tools only for a concrete need and keep them out of the Windows distribution.

## Development resource limits

- Cap committed memory across the entire test process tree at 8 GiB for ordinary tests. Use at most 16 GiB for heavy benchmarks and only when measurements need it. Prefer smaller limits.
- Enforce the tree-wide limit with a Windows Job Object or an equivalent OS mechanism. Run heavy checks sequentially with a timeout and guaranteed cleanup of their own descendants. Never terminate unrelated processes.
- Do not start heavy work at 85% system RAM usage. Stop it when usage reaches 85% and keep enough headroom to stay below 90%. Monitor VRAM and temporary disk usage as well.
- These limits apply to development tools. Application users retain the existing resource behavior.

See [Run from source on Windows](README.md#run-from-source-on-windows) for setup and [Development checks](README.md#development-checks) for focused tests.
