# Contributing

Start with the [Windows source setup](README.md#run-from-source-on-windows) and the [project guidelines](AGENTS.md). Use [Issues](https://github.com/apextalyn/ashenmere-ascii/issues) for reproducible bugs and feature proposals. Send vulnerability reports through the [private security channel](SECURITY.md).

Keep pull requests focused and describe how you verified the change. Use concise Conventional Commits in English for commits and PR titles, for example `fix: preserve project settings on reload`. Link a related issue when available and record any relevant skips with the test results.

After the first launch, run the focused CI checks from the repository root in PowerShell.

```powershell
.\tools\python.bat -m compileall -q src tests tools
.\tools\python.bat -B -m tools.run_capped --gib 2 --seconds 120 -- .\.runtime\app\Scripts\python.exe -B -m unittest -v `
  tests.test_sharp_baseline tests.test_natural_v2.NaturalV2.test_versioned_baseline `
  tests.test_studio.StudioTests.test_crop_invalid tests.test_studio.StudioTests.test_migration
```

Keep the [historical baselines](baseline/sharp-default/README.md) fixed. Provide provenance and distribution terms for any new third-party material. Use synthetic media or media you have permission to share when reporting or testing a change.
