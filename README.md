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
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="https://github.com/apextalyn/ashenmere-ascii/issues">Report a bug</a> ·
  <a href="#license">License</a>
</p>

<p align="center">
  <img src="docs/screenshots/startup-workspace.png" width="760" alt="Ashenmere ASCII at startup, with an animated ASCII ring in the empty preview">
</p>

Adjust the character set, colors, crop, and canvas in a live preview. Switch between Original and ASCII, or see both side by side in Compare. Copy a frame as text or export PNG, TXT, GIF, APNG, and MP4. MP4 supports constant or verified variable frame timing, source audio, and optional hardware H.264 encoding.

A saved project stores your settings and the path to the original media. Keep the media at that path to reopen the project.

Run from source using the steps below. Prebuilt binaries are currently unavailable. On first launch, `START.bat` or `START.sh` automatically installs the pinned Python dependencies into a local virtual environment.

<p align="center">
  <img src="docs/screenshots/ascii-workspace.png" width="760" alt="A mountain scene rendered as colored ASCII characters alongside the appearance controls">
</p>

## Run from source on Windows

Install Git and standard x64 [CPython](https://www.python.org/downloads/windows/) 3.12–3.15 with pip and the `py` command.

```powershell
git clone https://github.com/apextalyn/ashenmere-ascii.git
cd ashenmere-ascii
.\START.bat
```

## Run from source on Linux

Use x86_64 Linux with glibc 2.34+, Bash, CPython 3.12–3.15 with `venv` and pip, and a Wayland or X11 desktop. Install the Qt runtime libraries and a monospaced font. Example for Debian 13 or Ubuntu 24.04:

```bash
sudo apt install git python3-venv fonts-dejavu libegl1 libgl1 libglib2.0-0t64 \
  libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libsm6 \
  libwayland-client0 libwayland-cursor0 libwayland-egl1
git clone https://github.com/apextalyn/ashenmere-ascii.git
cd ashenmere-ascii
./START.sh
```

## License

Created by [apextalyn](https://github.com/apextalyn). Original code is licensed under [GPL-3.0-or-later](LICENSE). Original artwork, screenshots, and documentation are licensed under [CC BY 4.0](LICENSES/CC-BY-4.0.txt). See the [copyright notice](NOTICE.md) and [third-party notices](THIRD-PARTY-NOTICES.md) for attribution and upstream terms.
