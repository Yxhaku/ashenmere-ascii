# Ashenmere ASCII

- Start the Qt Quick app with `START.bat` on Windows or `START.sh` on Linux x86_64. See [Contributing](CONTRIBUTING.md) for tests, builds, and diagnostics.
- Preserve Natural Calibrated, Auto (sharp) startup and reset, project JSON compatibility, and export behavior. Keep the rendering fixtures and hashes fixed. Run the Sharp Default tests for rendering or default-setting changes and review any skips.
- Keep application code in `src/ashenmere_ascii/`, tests in `tests/`, docs in `docs/`, and developer tools in `tools/`. Use `.runtime/` for local environments, caches, and logs and `dist/` for Windows builds.
- Use `tools.run_capped` on Windows and Linux. Use at most 8 GiB for ordinary tests and 16 GiB for heavy benchmarks. Run heavy checks sequentially with timeouts and descendant cleanup. Stop at 85% system RAM use and monitor VRAM and scratch space.
