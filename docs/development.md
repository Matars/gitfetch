---
layout: default
title: Development
nav_order: 6
---

# Development

This project uses a Makefile for common development tasks.

## Setup

```bash
make install  # Install runtime dependencies
make dev      # Install in development mode (editable install)
```

## Testing

```bash
make test     # Run tests with pytest
```

The rendered layouts are compared with the files in `tests/snapshots/`. After an
intended visual change, update them with `UPDATE_SNAPSHOTS=1 make test` and
review the difference.

## Before and After Screenshots

Every pull request that changes what gitfetch looks like shows it before and
after. This compares your changes with `main` in three terminal sizes, using a
made-up profile. It needs Chrome, Chromium, Brave or Edge, and doesn't run on
Windows:

```bash
pip install -e ".[dev]"
python scripts/screenshots.py
```

Drag the images from the `screenshots` folder into the pull request. Use
`--size 80x24` for other sizes, and put options for gitfetch after `--`.
Maintainers can add `--publish 84` to upload the images for pull request 84 and
get the Markdown for its description.

For changes to live mode, `python scripts/live_video.py` records a GIF of it
while the window is resized. This also needs ffmpeg.

## Building Binaries

Standalone executables are built automatically on release via GitHub Actions.
To build locally:

```bash
pip install pyinstaller
pip install -e .
pyinstaller --onefile --name gitfetch --copy-metadata gitfetch --paths src run.py
```

## Development Workflow

1. Clone the repository
2. Run `make dev` to set up development environment
3. Make your changes
4. Run `make test` to ensure tests pass

## Project Structure

```
gitfetch/
├── .github/workflows/    # CI/CD workflows (ci, release, pages)
├── src/gitfetch/         # Main package
│   ├── __init__.py
│   ├── cli.py            # Command line interface
│   ├── config.py         # Configuration handling
│   ├── cache.py          # SQLite caching
│   ├── fetcher.py        # API data fetching
│   ├── display.py        # Arranging the sections to fit the window
│   ├── live.py           # Live mode
│   ├── graph.py          # Contribution graph
│   ├── sections.py       # Account, languages, active repos, achievements
│   ├── timeline.py       # Git history for --graph-timeline
│   ├── simulation.py     # Graphs for --text and --shape
│   ├── terminal.py       # Colors and text width
│   ├── providers.py      # Provider definitions
│   ├── stats.py          # Streak, total and language calculations
│   └── text_patterns.py  # ASCII art patterns
├── tests/                # Unit tests
├── scripts/              # Screenshots and recordings
├── docs/                 # Documentation site
├── run.py                # PyInstaller entry point
├── pyproject.toml        # Project configuration
├── setup.py              # Setup script
├── Makefile              # Development tasks
├── flake.nix / flake.lock # Nix flake
└── CHANGELOG.md          # Release changelog
```

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Ensure all tests pass
6. Submit a pull request

## License

This project is licensed under GPL-2.0. See [LICENSE](../LICENSE) for details.
