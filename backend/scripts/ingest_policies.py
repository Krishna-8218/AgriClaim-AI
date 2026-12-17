"""CLI script to ingest real insurance policy documents (PDF/DOCX/TXT) into Supabase pgvector."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.services.policy_ingestion import PolicyIngestionService


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Ingest actual crop insurance policy PDF, DOCX, or TXT files into AgriClaim AI pgvector."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=settings.policy_docs_dir,
        help="Directory containing real policy documents (default: POLICY_DOCS_DIR).",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Optional single PDF/DOCX/TXT file to ingest instead of a directory.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-embed and replace chunks even if the document SHA-256 hash matches.",
    )
    args = parser.parse_args()

    service = PolicyIngestionService(settings=settings)

    if args.file is not None:
        result = service.ingest_file(args.file, force=args.force)
        print(json.dumps(result, indent=2))
        return 0

    summary = service.ingest_directory(args.dir, force=args.force)
    print(json.dumps(summary, indent=2))
    if summary["files_found"] == 0:
        print(
            "\nNo .pdf, .docx, or .txt policy documents found. "
            f"Place actual policy files inside {args.dir} and re-run this script.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
