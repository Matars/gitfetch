# Changelog

## [Unreleased]

### Added
- `gitfetch --live` stays open, follows the window size and refreshes the data. Set `live = true` in the config to make it the default, and use `--once` to print once anyway

### Changed
- The pull requests and issues sections are replaced by the repositories you were recently active in, with their open issues and their ready and draft pull requests. This also works on GitLab, Gitea and Forgejo. `--no-issues` and `--no-pr` hide those numbers, and together the whole section
- Sections flow to fit the window instead of switching between three fixed layouts, so more information is shown in most window sizes
- The contributions achievement uses 🏆, as terminals disagree on the width of the old emoji

## [1.4.1] - 2026-12-24

### Fixed
- Pull request and issue counts no longer stop at 5
- Standalone binaries refresh their cache in the background and report their version
- The config file, which can contain access tokens, is now readable only by you
- The update notice no longer suggests `pip install gitfetch`, which installs an unrelated project
- The Homebrew install command works on Homebrew 6 and later
- The current streak no longer drops to 0 before your first contribution of the day
- GitLab no longer shows an "Unknown" language, and Gitea languages are shown as percentages
- GitLab and Gitea statistics include all repositories instead of only the first page
- The same username on two providers no longer shares one cache entry
- Custom text colors work instead of printing their hex code, and may be followed by a comment
- The `show_date` config option works
- `--graph-timeline` works when all other sections are hidden
- Achievements line up in the compact layout with a large `--width`

### Changed
- GitHub activity is fetched with one request instead of eight
- GitHub requests run in parallel, which makes a first run several times faster
- A failed GitHub request is reported instead of being shown and cached as an empty profile

## [1.4.0] - 2025-07-05

### Added
- Standalone binaries for Linux, macOS (Intel + Apple Silicon), and Windows via PyInstaller
- Tag-based release workflow: `git tag vX.Y.Z && git push origin vX.Y.Z` builds binaries, creates release, and updates Homebrew tap

### Fixed
- SourceHut provider: fixed GraphQL endpoint and stats fetching (#78)

### Changed
- Simplified setup.py configuration
- Clarified Homebrew tap uninstall instructions

## [1.3.3] - 2025-04-21
