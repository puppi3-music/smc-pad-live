# Contributing

Thanks for wanting to help. Bug reports, hardware findings, fixes, ports and
improvements to the guide are all welcome.

## Before you start

- **Found a bug?** Open an issue with the bug report form. Attach the lines from
  Live's `Log.txt` that mention `MVave` or `SMC`: they usually say what went
  wrong. [docs/INSTALL.md](docs/INSTALL.md) says where `Log.txt` lives.
- **Measured something on the hardware?** Use the hardware finding form. The
  reference in [docs/HARDWARE.md](docs/HARDWARE.md) is built from measurements,
  so say how you measured (the probe in [docs/PROBE.md](docs/PROBE.md), a MIDI
  monitor, …) and on which firmware or editor version.
- **Planning a larger change?** Open an issue first, so we can agree on the
  approach before you spend the time.

## Working on the scripts

Read [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) first: it explains how Live
loads the scripts, how the three of them share work, and the `_Framework`
pitfalls that fail silently.

1. Run the self-test. It runs all three scripts against a fake Live in under a
   second, with no DAW or controller needed:

   ```sh
   python3 tests/run.py
   ```

2. Add a check to the self-test for what you changed, where the fakes allow it.
3. Try it in Live with the controller if you can (copy the three script folders
   into Live's Remote Scripts folder, as in [docs/INSTALL.md](docs/INSTALL.md),
   and restart Live). Say in the pull
   request which Live version and OS you tried, or that you could not.
4. Raise `SCRIPT_REVISION` by one in each script you changed (it is at the top
   of `MVave_SMC_PAD/MVave_SMC_PAD.py` and the matching file in the other two
   folders). The script prints it in its `loaded (rev …)` line in `Log.txt`, so
   a bug report shows which version someone has installed.

Keep to the habits the code already has: `getattr`-guarded calls into Live's API,
log lines that print once, and comments that say *why*.

## Licensing of contributions

This repository uses two licences (see [LICENSE.md](LICENSE.md)):

- Code: your contribution is licensed under the AGPL 3.0 or later. Every code
  file starts with an `SPDX-License-Identifier: AGPL-3.0-or-later` line; add it
  to new files.
- Docs, the user guide and the photo: your contribution is licensed under
  CC BY-SA 4.0 (`SPDX-License-Identifier: CC-BY-SA-4.0`).

Only submit work you wrote yourself or have the right to submit.

## Conduct

Everyone taking part is expected to follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
