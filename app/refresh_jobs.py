import argparse
import subprocess
import sys

from app.enrich_batch import enrich_pending


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync Greenhouse boards and analyze pending jobs."
    )
    parser.add_argument("board", nargs="+", help="One or more Greenhouse board tokens")
    parser.add_argument("--limit", type=int, default=10, help="Maximum jobs to analyze")
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    failed_boards = []

    for board in args.board:
        result = subprocess.run(
            [sys.executable, "-u", "-m", "app.sync_greenhouse", board],
            check=False,
        )

        if result.returncode != 0:
            failed_boards.append(board)
            print(
                f"Board {board!r} failed with exit code {result.returncode}.",
                file=sys.stderr,
            )

    if len(failed_boards) < len(args.board):
        enrich_pending(limit=args.limit)

    if failed_boards:
        raise SystemExit(f"Failed Greenhouse boards: {', '.join(failed_boards)}")


if __name__ == "__main__":
    main()