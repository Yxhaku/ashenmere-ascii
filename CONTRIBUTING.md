# Contributing

## Runtime setup

On Windows, the launcher selects the newest installed standard x64 CPython from 3.15 through 3.12 via `py`. On Linux, it checks `python3.15` through `python3.12`, then `python3`. Launchers install pinned dependencies on first use and reuse the environment. If its base Python was removed or the environment is unavailable, rename `.runtime/app` (Windows) or `.runtime/app-linux` (Linux) and rerun the launcher. See the [README](README.md) for platform requirements.

## Code map

- [`qt_studio.py`](src/ashenmere_ascii/qt_studio.py) connects the Python app to the Qt Quick interface in [`qml/`](src/ashenmere_ascii/qml/).
- [`session.py`](src/ashenmere_ascii/session.py) manages preview and export jobs and reads and writes project JSON.
- [`studio_engine.py`](src/ashenmere_ascii/studio_engine.py) handles media input, ASCII rendering, and export. The adjacent `studio_*` modules cover rasterization, color calibration, acceleration, animation, timing, and encoding.
- [`tests/`](tests/) contains automated checks. [`tools/`](tools/) contains development launchers, build tools, and diagnostics.

## Windows tests and diagnostics

Run these commands from the repository root in PowerShell.

| Task | Command |
| --- | --- |
| Start the Qt Quick app | `.\START.bat` |
| Run the test suite | `.\tools\python.bat -m tools.run_capped --seconds 180 -- -m unittest discover -v` |
| Build a local Windows app | `.\BUILD-WINDOWS.bat --no-pause` |
| Check hardware encoders and run the WebGPU comparison | `.\tools\CHECK-GPU.bat` |

For focused tests, use `-m unittest -v` followed by the module or test name. The Windows guard defaults to 2 GiB and reports peak job commit and the drop in free space on the scratch volume. Use `--gpu` to sample NVIDIA VRAM. See the [project guidelines](AGENTS.md) for heavy checks.

Sharp Default startup and Auto (sharp) checks, generated-input rendering tests, project JSON checks, and media timing and export tests run without the private historical PNGs. The [Sharp Default](baseline/sharp-default/README.md) and [Natural v2](baseline/natural-v2/README.md) historical comparisons report skips when required PNGs or the recorded font and FreeType version are unavailable. Keep their fixtures and expected hashes fixed.

Desktop tests need a display. NVENC checks require a working NVIDIA encoder.

The [Windows](https://github.com/apextalyn/ashenmere-ascii/actions/workflows/windows.yml) and [Linux](https://github.com/apextalyn/ashenmere-ascii/actions/workflows/linux.yml) workflows run focused checks on pushes and pull requests to `main`.

## Linux tests and diagnostics

Follow the [Linux setup](README.md#run-from-source-on-linux), then run these commands from the repository root:

```bash
bash tools/python.sh -m tools.run_capped --gib 3 --seconds 180 -- -m unittest -v \
  tests.test_qt_studio tests.test_cfr tests.test_vfr tests.test_animation \
  tests.test_reliability tests.test_gpu.GPUFallback \
  tests.test_sharp_baseline tests.test_natural_v2 tests.test_run_capped
bash tools/python.sh -m tools.run_capped --seconds 60 -- -m tools.check_gpu
```

Qt normally selects the display backend. Set `QT_QPA_PLATFORM=wayland` or `QT_QPA_PLATFORM=xcb` to override it, and `QT_DEBUG_PLUGINS=1` to trace plugin loading. CI runs under Xvfb with `xcb` and `QT_QUICK_BACKEND=software`, which can bypass X11 driver problems. Use Qt's default graphics backend on Wayland. The software backend crashed in headless Weston.

Prior Linux source and media export checks used Debian 13 with Xvfb and Weston. CPU MP4 export with audio was verified. The VM lacked a physical GPU.

On Linux the guard reads `/proc` to sample total process-group RSS roughly every 100 ms. It kills processes that remain in that group on exit or when it detects a limit. Processes that create a separate session can escape the group, and brief memory spikes can occur between samples. RSS includes shared pages per process. The guard checks system RAM and scratch space on both platforms. `--gpu` samples NVIDIA VRAM when `nvidia-smi` is installed. `tools.check_gpu` probes H.264 encoding and WebGPU device creation separately.

## Local Windows builds

The build installs PyInstaller in `.runtime/build` and writes `dist/local/Ashenmere ASCII/Ashenmere ASCII.exe`. Keep the EXE beside its `_internal` folder and run tests separately. Public packages are pending review of the bundled libraries, their notices and matching source, LGPL replacement instructions, and codec patents.

The GPU check writes `.runtime/logs/gpu-report.txt`. Answer `y` to run a pixel comparison in `.runtime/gpu`. If needed, place a compatible `ffmpeg.exe` beside `START.bat` or the packaged EXE to try it first for hardware encoding.

For a timed Qt Quick preview comparison, run `-m tools.gpu_trial --skip-render --preview --photo image.png` through `tools.run_capped`. Supply a video as the positional argument to measure seeking. Hardware H.264 requires an encoder that passes the runtime probe.

## Submit changes

1. Fork the repository on GitHub and clone your fork.
2. Create a branch from `main` for your change.
3. Make the change and run the relevant checks above.
4. Push the branch to your fork and open a pull request against `apextalyn/ashenmere-ascii:main`. Keep it focused and include your test results and relevant skips.

Use [Issues](https://github.com/apextalyn/ashenmere-ascii/issues) for bugs and feature requests and the [private reporting form](SECURITY.md) for vulnerabilities. Use concise Conventional Commits in English. Share media you have permission to publish and document the source and license of any new third-party material.
