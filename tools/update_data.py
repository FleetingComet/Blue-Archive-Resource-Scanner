"""Small CLI to run the DataUpdateManager without forcing the main app to include network calls.

Usage:
    python -m tools.update_data
    python -m tools.update_data --type items
    python -m tools.update_data --no-retries
"""

import argparse

from src.utils.update.data_update_manager import DataUpdateManager


def main():
    mgr = DataUpdateManager()

    parser = argparse.ArgumentParser(
        description="Download the latest community data files."
    )
    parser.add_argument(
        "-t",
        "--type",
        choices=list(mgr.local_paths),
        help="Dataset to update (default: all).",
    )
    parser.add_argument(
        "--no-retries",
        action="store_true",
        help="Attempt each download only once.",
    )
    args = parser.parse_args()

    if args.no_retries:
        mgr.retries = 1

    if args.type:
        mgr.remote_sources = {args.type: mgr.DEFAULT_URLS[args.type]}

    mgr.update()


if __name__ == "__main__":
    main()
