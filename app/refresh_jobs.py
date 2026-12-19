import argparse
import subprocess
import sys

from app.enrich_batch import enrich_pending


SYNC_MODULES = {
    "greenhouse": "app.sync_greenhouse",
    "smartrecruiters": "app.sync_smartrecruiters",
    "recruitee": "app.sync_recruitee",
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync job boards and analyze pending jobs."
    )
    parser.add_argument(
        "board",
        nargs="+",
        help="Greenhouse board token, or SOURCE:NAME such as smartrecruiters:BoschGroup or recruitee:accedia",
    )
    parser.add_argument("--limit", type=int, default=10, help="Maximum jobs to analyze")
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    # A bare name stays a Greenhouse board, so existing cron lines keep working.
    boards = [board.rpartition(":")[::2] for board in args.board]
    unknown = [source for source, _ in boards if source and source not in SYNC_MODULES]
    if unknown:
        parser.error(f"Unknown source: {', '.join(unknown)}")

    failed_boards = []

    for (source, name), board in zip(boards, args.board):
        module = SYNC_MODULES[source or "greenhouse"]
        result = subprocess.run(
            [sys.executable, "-u", "-m", module, name],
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
        raise SystemExit(f"Failed boards: {', '.join(failed_boards)}")


if __name__ == "__main__":
    main()
