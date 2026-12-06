import subprocess
import argparse
import sys

from app.enrich_batch import enrich_pending


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync a Greenhouse board and analyze pending jobs."
    )
    parser.add_argument("board", nargs="+" , help="Greenhouse board token, for example conga")
    parser.add_argument("--limit", type=int, default=10, help="Maximum jobs to analyze")
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    for board in args.board:
        subprocess.run(
            [sys.executable, "-u", "-m", "app.sync_greenhouse", board],
            check=True,
        )

    enrich_pending(limit=args.limit)


if __name__ == "__main__":
    main()