import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.services.vector_migration import reindex_indexed_documents


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Re-index stored PDFs into the separate Gemini Chroma collection."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Create Gemini embeddings; without this flag only check stored originals.",
    )
    args = parser.parse_args()

    settings = get_settings()
    engine = create_engine(settings.resolve_database_url(), pool_pre_ping=True)
    try:
        with Session(engine) as db:
            report = reindex_indexed_documents(
                db,
                settings,
                execute=args.execute,
            )
    finally:
        engine.dispose()

    print(
        json.dumps(
            {"mode": "execute" if args.execute else "dry-run", **asdict(report)},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
