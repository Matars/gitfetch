"""
Command-line interface for gitfetch
"""

import argparse
import os
import sys
import subprocess
from typing import Optional

import readchar

from .display import DisplayFormatter
from .cache import CacheManager
from .config import ConfigManager
from .providers import ProviderConfig, PROVIDER_ENV_VARS, PROVIDER_DEFAULT_URLS
from .simulation import grid_to_weeks, shapes_to_grid, text_to_grid
from . import __version__, live


def _background_refresh_cache_subprocess(username: str) -> int:
    """
    Background cache refresh function that runs as a standalone script.
    This is called by the subprocess, not directly.
    Returns the exit code.
    """
    try:
        # Re-create components
        config_manager = ConfigManager()
        provider_config = config_manager.get_provider_config()
        if not provider_config:
            exit(1)
        if not provider_config.url:
            exit(1)

        cache_manager = _create_cache_manager(config_manager, provider_config)

        fetcher = _create_fetcher(
            provider_config.name, provider_config.url, provider_config.token or None
        )

        fresh_user_data, fresh_stats = fetcher.fetch_all(username)
        cache_manager.cache_user_data(username, fresh_user_data, fresh_stats)
        return 0
    except Exception:
        # Silent fail - this is background refresh
        return 1


def _create_cache_manager(config_manager: ConfigManager,
                          provider_config: ProviderConfig) -> CacheManager:
    """Create the cache for the configured provider."""
    return CacheManager(
        cache_expiry_minutes=config_manager.get_cache_expiry_minutes(),
        namespace=f"{provider_config.name}:{provider_config.url}",
    )


def _spawn_background_refresh(username: str) -> subprocess.Popen:
    """Refresh the cache in a process that outlives this one."""
    env = os.environ.copy()
    if getattr(sys, 'frozen', False):
        # The standalone binary is gitfetch itself, not a Python interpreter
        command = [sys.executable]
        # Unpack separately, as our own files are deleted when we exit
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    else:
        command = [sys.executable, "-m", "gitfetch.cli"]

    return subprocess.Popen(
        [*command, "--background-refresh", username],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=True,  # detach from parent
        env=env,
    )


def _create_formatter(args: argparse.Namespace,
                      config_manager: ConfigManager) -> DisplayFormatter:
    """Create a formatter with the options from the command line."""
    # Months don't line up with a simulated graph
    hide_date = args.no_date or args.text or args.shape

    return DisplayFormatter(
        config_manager,
        custom_box=args.custom_box,
        show_date=False if hide_date else None,
        graph_only=args.graph_only,
        show_achievements=not args.no_achievements,
        show_languages=not args.no_languages,
        show_issues=not args.no_issues,
        show_pr=not args.no_pr,
        show_account=not args.no_account,
        show_grid=not args.no_grid,
        custom_width=args.width,
        custom_height=args.height,
        graph_timeline=args.graph_timeline,
        spaced=args.spaced or not args.not_spaced,
    )


def _use_live_mode(args: argparse.Namespace,
                   config_manager: ConfigManager) -> bool:
    """Return whether to stay open instead of printing once."""
    if args.once or not live.is_supported():
        return False
    return args.live or config_manager.get_live()


def _debug_enabled() -> bool:
    """Return True when debug mode is enabled via env var."""
    value = os.environ.get('DEBUG')
    if value is None:
        # Backward compatibility with older env var name.
        value = os.environ.get('GITFETCH_DEBUG')

    if value is None:
        return False

    return value.strip().lower() not in {'', '0', 'false', 'no', 'off'}


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="""A neofetch-style CLI tool for git.
Supports GitHub, GitLab, Gitea, and Sourcehut.""",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument(
        "username",
        nargs="?",
        help="Username to fetch stats for"
    )

    general_group = parser.add_argument_group('\033[92mGeneral Options\033[0m')
    general_group.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass cache and fetch fresh data"
    )

    mode_group = general_group.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Stay open, follow the window size and refresh the data"
    )

    mode_group.add_argument(
        "--once",
        action="store_true",
        help="Print once and exit, even if live mode is on in the config"
    )

    general_group.add_argument(
        "--clear-cache",
        action="store_true",
        help="Clear the cache and exit"
    )

    general_group.add_argument(
        "--version",
        action="store_true",
        help="Show version and check for updates"
    )

    general_group.add_argument(
        "--change-provider",
        action="store_true",
        help="Change the configured git provider"
    )

    # Hidden argument for background cache refresh
    general_group.add_argument(
        "--background-refresh",
        type=str,
        help=argparse.SUPPRESS  # Hide from help
    )

    general_group.add_argument(
        "--local",
        action="store_true",
        help="Fetch data specific to current local repo (requires .git folder)"
    )

    visual_group = parser.add_argument_group('\033[94mVisual Options\033[0m')
    visual_group.add_argument(
        "--spaced",
        action="store_true",
        help="Enable spaced layout"
    )

    visual_group.add_argument(
        "--not-spaced",
        action="store_true",
        help="Disable spaced layout"
    )

    visual_group.add_argument(
        "--custom-box",
        type=str,
        help="Custom character for contribution blocks (e.g., '■', '█')"
    )

    visual_group.add_argument(
        "--graph-only",
        action="store_true",
        help="Show only the contribution graph"
    )

    visual_group.add_argument(
        "--width",
        type=int,
        help="Set custom width for contribution graph"
    )

    visual_group.add_argument(
        "--height",
        type=int,
        help="Set custom height for contribution graph"
    )

    visual_group.add_argument(
        "--text",
        type=str,
        help="Display text as contribution graph pattern (simulation only)"
    )

    visual_group.add_argument(
        "--shape",
        nargs='+',
        help=("Display one or more predefined shapes as contribution graph "
              "(simulation only). Provide multiple shapes after the option: "
              "--shape kitty kitty")
    )

    visual_group.add_argument(
        "--graph-timeline",
        action="store_true",
        help="Show git timeline graph instead of contribution graph"
    )

    visibility_group = parser.add_argument_group('\033[95mVisibility\033[0m')
    visibility_group.add_argument(
        "--no-date",
        action="store_true",
        help="Hide month/date labels on contribution graph"
    )

    visibility_group.add_argument(
        "--no-achievements",
        action="store_true",
        help="Hide achievements section"
    )

    visibility_group.add_argument(
        "--no-languages",
        action="store_true",
        help="Hide languages section"
    )

    visibility_group.add_argument(
        "--no-issues",
        action="store_true",
        help="Hide issues in the active repos"
    )

    visibility_group.add_argument(
        "--no-pr",
        action="store_true",
        help="Hide pull requests in the active repos"
    )

    visibility_group.add_argument(
        "--no-account",
        action="store_true",
        help="Hide account information section"
    )

    visibility_group.add_argument(
        "--no-grid",
        action="store_true",
        help="Hide contribution grid/graph"
    )

    return parser.parse_args()


def main() -> int:
    """Main entry point for gitfetch CLI."""
    try:
        args = parse_args()

        # Check for --local flag (must come before config init)
        if args.local:
            if not os.path.exists('.git'):
                print("Error: --local requires .git folder", file=sys.stderr)
                return 1

            # Local mode: no config, no remote API — read from .git directly
            from .fetcher import BaseFetcher

            config_manager = ConfigManager()
            weeks = BaseFetcher._build_contribution_graph_from_git()
            if not weeks:
                print("No contributions found in local repository.")
                return 0

            stats = {'contribution_graph': weeks}
            repo_name = os.path.basename(os.path.abspath('.'))
            user_data = {
                'name': repo_name,
                'bio': 'local repository',
                'website': '',
            }

            formatter = _create_formatter(args, config_manager)
            if _use_live_mode(args, config_manager):
                live.LiveView(formatter, (user_data, stats)).run()
            else:
                formatter.display(user_data, stats)
            return 0

        # Handle background refresh mode (hidden feature)
        if args.background_refresh:
            return _background_refresh_cache_subprocess(
                args.background_refresh)

        if args.change_provider:
            config_manager = ConfigManager()
            print("🔄 Changing git provider...\n")
            if not _initialize_gitfetch(config_manager):
                print("Error: Failed to change provider", file=sys.stderr)
                return 1
            print("\n✅ Provider changed successfully!")
            return 0

        if args.version:
            print(f"gitfetch version: {__version__}")
            # Check for updates from GitHub
            import requests
            try:
                resp = requests.get(
                    "https://api.github.com/repos/Matars/gitfetch/releases/latest", timeout=3)
                if resp.status_code == 200:
                    latest = resp.json()["tag_name"].lstrip("v")
                    if latest != __version__:
                        print(f"\033[93mUpdate available: {latest}\n"
                              + "Get it at: https://github.com/Matars/gitfetch/releases/latest\n"
                              + "Or update using your package manager:\n"
                              + "\t\tbrew update && brew upgrade gitfetch\n"
                              + "\t\tyay -Syu gitfetch-python\033[0m")
                    else:
                        print("You are using the latest version.")
                else:
                    print("Could not check for updates.")
            except Exception:
                print("Could not check for updates.")
            return 0

        # Initialize config
        config_manager = ConfigManager()

        # Check if gitfetch is initialized
        if not config_manager.is_initialized():
            print("🚀 Welcome to gitfetch! Let's set up your configuration.\n")
            if not _initialize_gitfetch(config_manager):
                print("Error: Initialization failed", file=sys.stderr)
                return 1
            print("\n✅ Configuration saved! You can now use gitfetch.\n")

        # Initialize components
        provider_config = config_manager.get_provider_config()
        if not provider_config:
            print("Provider not set. Run: gitfetch --change-provider")
            return 1
        if not provider_config.url:
            print("Provider URL not set. Run: gitfetch --change-provider")
            return 1

        cache_manager = _create_cache_manager(config_manager, provider_config)

        fetcher = _create_fetcher(
            provider_config.name, provider_config.url, provider_config.token or None
        )

        formatter = _create_formatter(args, config_manager)
        use_live_mode = _use_live_mode(args, config_manager)

        # If --text or --shape provided, simulate contribution graph
        # and reuse cached metadata (issues, PRs, languages, achievements)
        if args.text or args.shape:
            if args.text and args.shape:
                print("Error: --text and --shape cannot be used together",
                      file=sys.stderr)
                return 1

            try:
                grid = (text_to_grid(args.text) if args.text
                        else shapes_to_grid(args.shape))
                weeks = grid_to_weeks(grid)
            except Exception as e:
                print(f"Error generating graph: {e}", file=sys.stderr)
                return 1

            # Try to reuse cached user metadata/stats when available
            lookup_username = args.username or config_manager.get_default_username()
            cached_user = None
            cached_stats = None
            if lookup_username:
                # Prefer fresh cache, but fall back to stale cache so
                # simulated graphs can still show metadata like streaks
                cached_user = (
                    cache_manager.get_cached_user_data(lookup_username)
                    or cache_manager.get_stale_cached_user_data(lookup_username)
                )
                cached_stats = (
                    cache_manager.get_cached_stats(lookup_username)
                    or cache_manager.get_stale_cached_stats(lookup_username)
                )

            if cached_stats:
                # Replace only the contribution graph with our simulated weeks
                cached_stats['contribution_graph'] = weeks
                stats = cached_stats
            else:
                stats = {'contribution_graph': weeks}

            if cached_user:
                user_data = cached_user
                display_name = cached_user.get('name') or lookup_username
            else:
                # Minimal fallback user_data for display purposes
                display_name = (
                    args.username
                    or (args.text if args.text else ' '.join(args.shape) if args.shape else None)
                )
                user_data = {
                    'name': display_name,
                    'bio': '',
                    'website': '',
                }

            if display_name == None:
                print("display name not set")
                return 1

            if use_live_mode:
                live.LiveView(formatter, (user_data, stats)).run()
            else:
                formatter.display(user_data, stats)
            return 0

        # Handle cache clearing
        if args.clear_cache:
            cache_manager.clear()
            print("Cache cleared successfully!")
            return 0

        # Get username
        username = (
            args.username
            or config_manager.get_default_username()
            or None
        )

        if not username:
            # Fall back to authenticated user
            try:
                username = fetcher.get_authenticated_user()
                # Save as default for future use
                config_manager.set_default_username(username)
                config_manager.save()
            except Exception:
                username = _prompt_username()

        if not username:
            print("Error: Username is required", file=sys.stderr)
            return 1

        def load_cached():
            """Return the cached data, however old, or None."""
            user_data = cache_manager.get_stale_cached_user_data(username)
            stats = cache_manager.get_stale_cached_stats(username)
            if user_data is None or stats is None:
                return None
            return user_data, stats

        def show(user_data, stats, outdated=False) -> None:
            """Display the data, and update it if it is outdated."""
            if use_live_mode:
                minutes = config_manager.get_cache_expiry_minutes()
                live.LiveView(
                    formatter, (user_data, stats),
                    start_refresh=lambda: _spawn_background_refresh(username),
                    load=load_cached,
                    interval=max(1, minutes) * 60,
                ).run(refresh_now=outdated)
                return

            formatter.display(user_data, stats)
            if outdated:
                try:
                    _spawn_background_refresh(username)
                except Exception:
                    # If subprocess fails, silently continue
                    pass

        # Fetch data (with or without cache)
        try:
            use_cache = not args.no_cache

            if use_cache:
                user_data = cache_manager.get_cached_user_data(username)
                stats = cache_manager.get_cached_stats(username)

                # If fresh cache is available, just display
                if user_data is not None and stats is not None:
                    show(user_data, stats)
                    return 0

                # Try stale cache for immediate display
                stale_data = load_cached()
                if stale_data is not None:
                    show(*stale_data, outdated=True)
                    return 0

                # No cache at all so fall through to fresh fetch

            # Either no_cache or no valid cache so just fetch fresh data
            user_data, stats = fetcher.fetch_all(username)
            cache_manager.cache_user_data(username, user_data, stats)

            # Display the results
            show(user_data, stats)
            return 0

        except Exception as e:
            # When debugging, print full traceback to help diagnose issues
            # (useful when users report errors from package builds / other
            # environments where the short error message is not enough).
            try:
                import traceback
                if _debug_enabled():
                    traceback.print_exc()
                else:
                    print(f"Error: {e}", file=sys.stderr)
            except Exception:
                # Fallback to simple message if traceback printing fails
                print(f"Error: {e}", file=sys.stderr)
            return 1

    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)
        return 130


def _prompt_username() -> Optional[str]:
    """Prompt user for username if not provided."""
    try:
        username = input("Enter username: ").strip()
        return username if username else None
    except (KeyboardInterrupt, EOFError):
        print()
        return None


def _prompt_provider() -> Optional[str]:
    """Prompt user for git provider with interactive selection."""
    providers = [
        ('github', 'GitHub'),
        ('gitlab', 'GitLab'),
        ('gitea', 'Gitea/Forgejo/Codeberg'),
        ('sourcehut', 'Sourcehut')
    ]

    selected = 0

    try:
        while True:
            # Clear screen and print header
            print("\033[2J\033[H", end="")
            print("Choose your git provider:")
            print()

            # Print options with cursor
            for i, (key, name) in enumerate(providers):
                indicator = "●" if i == selected else "○"
                print(f"{indicator} {name}")

            print()
            print("Use ↑/↓ or j/k to navigate, Enter to confirm")

            # Read key
            key = readchar.readkey()

            if key == readchar.key.UP or key == 'k':
                selected = (selected - 1) % len(providers)
            elif key == readchar.key.DOWN or key == 'j':
                selected = (selected + 1) % len(providers)
            elif key == readchar.key.ENTER:
                print()  # New line after selection
                return providers[selected][0]

    except (KeyboardInterrupt, EOFError):
        print()
        return None


def _create_fetcher(provider: str, base_url: str, token: Optional[str] = None):
    """Create the appropriate fetcher for the provider."""
    if provider == 'github':
        from .fetcher import GitHubFetcher
        return GitHubFetcher(token)
    elif provider == 'gitlab':
        from .fetcher import GitLabFetcher
        return GitLabFetcher(base_url, token)
    elif provider == 'gitea':
        from .fetcher import GiteaFetcher
        return GiteaFetcher(base_url, token)
    elif provider == 'sourcehut':
        from .fetcher import SourcehutFetcher
        return SourcehutFetcher(base_url, token)
    else:
        raise ValueError(f"Unsupported provider: {provider}")


def _initialize_gitfetch(config_manager: ConfigManager) -> bool:
    """
    Initialize gitfetch by creating config directory and setting
    multiple configuration options.

    Args:
        config_manager: ConfigManager instance

    Returns:
        True if initialization succeeded, False otherwise
    """
    try:
        # Ask user for git provider
        provider = _prompt_provider()
        if not provider:
            return False

        # Determine URL for provider
        if provider == 'github':
            url = PROVIDER_DEFAULT_URLS.get('github', 'https://api.github.com')
        elif provider == 'gitlab':
            url = PROVIDER_DEFAULT_URLS.get('gitlab', 'https://gitlab.com')
        elif provider == 'gitea':
            url = input("Enter Gitea/Forgejo/Codeberg URL: ").strip()
            if not url:
                print("Provider URL required", file=sys.stderr)
                return False
        elif provider == 'sourcehut':
            url = PROVIDER_DEFAULT_URLS.get('sourcehut', 'https://git.sr.ht')
        else:
            print(f"Unsupported provider: {provider}", file=sys.stderr)
            return False

        # Ask for token (optional - only for extra rate limits)
        token = ''
        env_var = PROVIDER_ENV_VARS.get(provider, '')
        
        # Make it clear CLI is required, token is optional for rate limits
        if provider in ['github', 'gitlab']:
            cli_name = 'gh' if provider == 'github' else 'glab'
            print(f"\nNote: {cli_name} CLI is required for authentication.")
            print(f"Token is optional but increases rate limits.\n")
        
        token_msg = f"Enter your {provider} personal access token"
        token_msg += f"\n(optional - for higher rate limits, press Enter to skip"
        if env_var:
            token_msg += f", or set {env_var} env var"
        token_msg += "): "

        token_input = input(token_msg).strip()
        if token_input:
            token = token_input

        # Create provider config
        provider_config = ProviderConfig(
            name=provider,
            username='',  # Will be set after fetcher auth
            url=url,
            token=token
        )

        # Create fetcher to get authenticated user
        fetcher = _create_fetcher(provider, url, token or None)

        # Try to get authenticated user
        try:
            username = fetcher.get_authenticated_user()
            # Show auth status with token info
            token_status = "with token" if token else "without token (limited rate)"
            print(f"✓ Authenticated as: {username} ({token_status})")
            provider_config.username = username
        except Exception as e:
            print(f"Could not get authenticated user: {e}")
            if provider == 'github':
                print("Please install gh CLI and run: gh auth login")
            elif provider == 'gitlab':
                print("Please install glab CLI and run: glab auth login")
            else:
                print("Please ensure you have a valid token configured")
            return False

        # Ask for cache expiry time
        cache_expiry_input = input(
            "Cache expiry in minutes (default: 15, Enter for default): "
        ).strip()
        if cache_expiry_input:
            try:
                cache_expiry = int(cache_expiry_input)
                if cache_expiry < 1:
                    print("Cache expiry must be >= 1 min. Using default: 15")
                    cache_expiry = 15
                config_manager.set_cache_expiry_minutes(cache_expiry)
            except ValueError:
                print("Invalid input. Using default: 15 minutes.")
                config_manager.set_cache_expiry_minutes(15)
        else:
            config_manager.set_cache_expiry_minutes(15)

        # Save configuration using new provider config system
        config_manager.set_provider_config(provider_config)
        config_manager.set_default_username(username)
        config_manager.save()

        return True

    except Exception as e:
        print(f"Error during initialization: {e}", file=sys.stderr)
        return False


if __name__ == "__main__":
    sys.exit(main())
