<p align="center">
  <img src="src/ashenmere_ascii/assets/ashenmere.svg" width="88" alt="Ashenmere ASCII logo">
</p>

<h1 align="center">Ashenmere ASCII</h1>

<p align="center"><em>Every frame, a thousand characters.</em></p>

<p align="center">Convert images, GIFs, and video to ASCII art locally on Windows and Linux x86_64.</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-48484c?style=flat-square&amp;labelColor=242427" alt="Platforms: Windows and Linux">
  <img src="https://img.shields.io/badge/runtime-Python%203.12%20to%203.15-48484c?style=flat-square&amp;labelColor=242427" alt="Runtime: Python 3.12 to 3.15">
  <img src="https://img.shields.io/badge/code-GPL--3.0--or--later-48484c?style=flat-square&amp;labelColor=242427" alt="Code license: GPL-3.0-or-later">
</p>

<p align="center">
  Run from source on <a href="#run-from-source-on-windows">Windows</a> or <a href="#run-from-source-on-linux">Linux</a> ·
  <a href="docs/screenshots/compare-workspace.png">Compare view</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="#license">License</a>
</p>

<p align="center">
  <img src="docs/screenshots/startup-workspace.png" width="760" alt="Ashenmere ASCII at startup, with an animated ASCII ring in the empty preview">
</p>

Adjust the character set, colors, crop, and canvas in a live preview. Switch between Original, ASCII, and Compare. Copy a frame as text or export PNG, TXT, GIF, APNG, and MP4. MP4 supports constant or verified variable frame timing, source audio, and optional hardware H.264 encoding.

<p align="center">
  <img src="docs/screenshots/ascii-workspace.png" width="760" alt="A mountain scene rendered as colored ASCII characters alongside the appearance controls">
</p>

## Run from source on Windows

Use a standard x64 [CPython](https://www.python.org/downloads/windows/) installation (3.12, 3.13, 3.14, or 3.15) with pip, Tcl/Tk, and the `py` command from the Python install manager or Windows Python Launcher. The first run uses the newest compatible version already installed. Later launches reuse the project's virtual environment. Clone the repository and run the Windows launcher.

```powershell
git clone https://github.com/apextalyn/ashenmere-ascii.git
cd ashenmere-ascii
.\START.bat
```

The first run installs the pinned application dependencies in `.runtime/app`. If you remove the Python installation used to create that environment, rename `.runtime/app` and run `START.bat` again to create a fresh one. Select **Open media** to load a file.

See [Contributing](CONTRIBUTING.md) for tests, GPU diagnostics, and local Windows builds. A downloadable Windows package is pending review of third-party distribution terms and codec patents.

## Run from source on Linux

Use a glibc-based x86_64 distribution (glibc 2.34 or newer), Bash, standard CPython 3.12–3.15 with `venv` and pip, and a Wayland or X11 desktop. Qt needs the system display libraries and the renderer needs a monospaced font such as DejaVu Sans Mono. On Debian 13 or Ubuntu 24.04, install the runtime libraries with:

```bash
sudo apt install python3-venv fonts-dejavu libegl1 libgl1 libglib2.0-0t64 \
  libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libsm6 \
  libwayland-client0 libwayland-cursor0 libwayland-egl1
git clone https://github.com/apextalyn/ashenmere-ascii.git
cd ashenmere-ascii
./START.sh
```

On first launch, the script checks `python3.15` through `python3.12` on `PATH`, then checks `python3` if needed. It downloads pinned wheels into the local pip cache and installs them in `.runtime/app-linux`. Later launches reuse that environment. If its base Python has been removed, rename `.runtime/app-linux` and run the launcher again.

Qt normally selects the display backend. To choose it explicitly, use `QT_QPA_PLATFORM=wayland ./START.sh` on Wayland or `QT_QPA_PLATFORM=xcb ./START.sh` on X11. For plugin load errors, rerun with `QT_DEBUG_PLUGINS=1`. On X11, `QT_QUICK_BACKEND=software` can bypass OpenGL driver issues. On Wayland, use Qt's default graphics backend. Forcing the software backend with client-side decorations crashed in the headless Weston test environment.

Source launch and media export were verified in a Debian 13 x86_64 VM with Xvfb (X11) and Weston (Wayland). CPU encoding was verified for MP4 with sound. The VM had no physical GPU. Hardware H.264 requires an encoder that passes the runtime probe on your system. See [Contributing](CONTRIBUTING.md#linux-tests-and-diagnostics) for the diagnostic command and test setup.

## License

Created by [apextalyn](https://github.com/apextalyn). Original code is licensed under [GPL-3.0-or-later](LICENSE). Original artwork, screenshots, and documentation are licensed under [CC BY 4.0](LICENSES/CC-BY-4.0.txt). See the [copyright notice](NOTICE.md) and [third-party notices](THIRD-PARTY-NOTICES.md) for attribution and upstream terms.
