<p align="center">
  <img src="src/ashenmere_ascii/assets/ashenmere.svg" width="72" alt="Ashenmere ASCII mark">
</p>

<h1 align="center">Ashenmere ASCII</h1>

<p align="center">Turn images, GIFs, and video into ASCII art on your own machine.</p>

<p align="center">Created by <a href="https://github.com/apextalyn">apextalyn</a></p>

[Run from source](#run-from-source-on-windows) · [Contribute](CONTRIBUTING.md) · [Report a vulnerability](SECURITY.md) · [License](#license)

![Ashenmere ASCII in dark mode, with a mountain scene rendered as colored characters and appearance controls alongside](docs/screenshots/ascii-workspace.png)

## From media to ASCII

- **Tune the image.** Natural v2 maps light and color to characters. Adjust the character set, columns, crop, and background. Auto (sharp) is the default output size.
- **See the difference.** Switch between Original, ASCII, and Compare. Zoom in to inspect individual glyphs.
- **Take it out of the app.** Copy the current frame as text, or export PNG, TXT, GIF, APNG, and MP4. MP4 supports exact CFR or verified source VFR timing and optional source audio. Hardware H.264 encoding is available on supported systems, with software fallback.

[See the Compare workspace](docs/screenshots/compare-workspace.png). The screenshots use an original synthetic demo scene.

## Run from source on Windows

1. Install 64-bit CPython 3.15 with the Windows Python Launcher (`py`) and Tcl/Tk. The accepted development environment used Python 3.15.2.
2. Clone and open the project.

   ```powershell
   git clone https://github.com/apextalyn/ashenmere-ascii.git
   cd ashenmere-ascii
   .\START.bat
   ```

   The first launch installs the pinned direct dependencies into `.runtime/app`. Later launches reuse that environment.
3. Choose **Open media**, adjust the preview, and select **Export**.

The source launcher uses the native libraries provided by installed Python packages. A public Windows package is pending third-party distribution and H.264/AAC patent review.

### Development checks

[Source checks](https://github.com/apextalyn/ashenmere-ascii/actions/workflows/windows.yml) cover Python syntax and focused tests on pushes and pull requests to `main`. See [Contributing](CONTRIBUTING.md) to reproduce them locally.

[Sharp Default](baseline/sharp-default/README.md) and [Natural v2](baseline/natural-v2/README.md) document the reference settings. The historical tests report absent local PNGs as skips. Exact pixel comparison also requires the recorded font and FreeType version.

## License

Copyright © 2026 apextalyn. The Ashenmere ASCII source code is licensed under [GNU GPL version 3 or later](LICENSE) (`GPL-3.0-or-later`). See the [copyright notice](NOTICE.md) and [third-party notices](THIRD-PARTY-NOTICES.md) for Cascii, Inter, and dependency attribution.
