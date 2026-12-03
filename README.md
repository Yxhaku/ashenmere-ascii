<p align="center">
  <img src="src/ashenmere_ascii/assets/ashenmere.svg" width="72" alt="Ashenmere ASCII mark">
</p>

<h1 align="center">Ashenmere ASCII</h1>

<p align="center">Turn images, GIFs, and video into ASCII art on your own machine.</p>

<p align="center">Created by apextalyn</p>

![Ashenmere ASCII in dark mode, with a mountain scene rendered as colored characters and appearance controls alongside](docs/screenshots/ascii-workspace.png)

## From media to ASCII

- **Tune the image.** Natural v2 maps light and color to characters. Adjust the character set, columns, crop, and background. Auto (sharp) is the default output size.
- **See the difference.** Switch between Original, ASCII, and Compare. Zoom in to inspect individual glyphs.
- **Take it out of the app.** Copy the current frame as text, or export PNG, TXT, GIF, APNG, and MP4. MP4 supports exact CFR or verified source VFR timing and optional source audio. Hardware H.264 encoding is available on supported systems, with software fallback.

![Compare view showing the original mountain scene on the left and the ASCII rendering on the right](docs/screenshots/compare-workspace.png)

*Both screenshots use an original synthetic demo scene.*

## Run from source on Windows

1. Install 64-bit CPython 3.15 with the Windows Python Launcher (`py`) and Tcl/Tk. The accepted development environment used Python 3.15.2.
2. Open the source folder and run `START.bat`. The first run downloads the pinned direct dependencies into `.runtime/app`. Later runs reuse that environment.
3. Choose **Open media**, adjust the preview, and select **Export**.

The source launcher uses the native libraries provided by installed Python packages. This repository contains no packaged EXE or DLLs. A Windows candidate passed local technical acceptance. A public Windows package is pending third-party distribution and H.264/AAC patent review. GitHub Actions provides a manual syntax check.

### Development checks

After the first launch, run the focused tests from the repository root in PowerShell.

```powershell
.\tools\python.bat -B -m tools.run_capped --gib 2 --seconds 120 -- .\.runtime\app\Scripts\python.exe -B -m unittest -v tests.test_studio tests.test_acceleration tests.test_cfr tests.test_vfr
```

[Sharp Default](baseline/sharp-default/README.md) and [Natural v2](baseline/natural-v2/README.md) document the reference settings. Exact pixel comparison requires the recorded fixtures, font, and FreeType version. The original Sharp Default image fixtures are kept separately.

## License

Copyright © 2026 apextalyn. The Ashenmere ASCII source code is licensed under [GNU GPL version 3 or later](LICENSE) (`GPL-3.0-or-later`). See the [copyright notice](NOTICE.md) and [third-party notices](THIRD-PARTY-NOTICES.md) for Cascii, Inter, and dependency attribution.
