<p align="center">
  <img src="src/ashenmere_ascii/assets/ashenmere.svg" width="72" alt="Ashenmere ASCII mark">
</p>

<h1 align="center">Ashenmere ASCII</h1>

<p align="center">Turn images, GIFs, and video into ASCII art on your Windows PC.</p>

![Ashenmere ASCII showing an original mountain scene rendered in color](docs/screenshots/ascii-workspace.png)

Adjust the character set, colors, crop, and canvas in a live preview. Switch between Original, ASCII, and [Compare](docs/screenshots/compare-workspace.png). Copy a frame as text or export PNG, TXT, GIF, APNG, and MP4. MP4 supports constant or verified variable frame timing, source audio, and optional hardware H.264 encoding.

## Run from source on Windows

Install 64-bit [Python 3.15](https://www.python.org/downloads/windows/) with the Windows Python Launcher (`py`) and Tcl/Tk. Clone the repository and run the Windows launcher.

```powershell
git clone https://github.com/apextalyn/ashenmere-ascii.git
cd ashenmere-ascii
.\START.bat
```

The first run installs the pinned application dependencies in `.runtime/app`. Select **Open media** to load a file. All processing takes place on your machine.

See [Contributing](CONTRIBUTING.md) for tests, GPU diagnostics, and local Windows builds. A downloadable Windows package is pending review of third-party distribution terms and codec patents.

## License

Created by [apextalyn](https://github.com/apextalyn). Original code is licensed under [GPL-3.0-or-later](LICENSE). Original artwork, screenshots, and documentation are licensed under [CC BY 4.0](LICENSES/CC-BY-4.0.txt). See the [copyright notice](NOTICE.md) and [third-party notices](THIRD-PARTY-NOTICES.md) for attribution and upstream terms.
