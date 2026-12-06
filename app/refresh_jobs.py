
import argparse

from app.enrich_batch import enrich_pending
from app.sync_greenhouse import sync_board


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync a Greenhouse board and analyze pending jobs."
    )
    parser.add_argument("board", help="Greenhouse board token, for example conga")
    parser.add_argument("--limit", type=int, default=10, help="Maximum jobs to analyze")
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    sync_board(args.board, dry_run=False)
    enrich_pending(limit=args.limit)


if __name__ == "__main__":
    main()