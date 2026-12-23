"""CLI script to ingest verified ICAR / KVK / agricultural university documents into pgvector."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.services.agri_knowledge_service import AgriKnowledgeService


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Ingest verified ICAR / KVK / agricultural advisory PDF, DOCX, or TXT files into AgriClaim AI."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=settings.agri_docs_dir,
        help="Directory containing verified agricultural advisory files.",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Optional single PDF/DOCX/TXT advisory file to ingest.",
    )
    parser.add_argument("--source-name", type=str, default=None, help="Source organization name (e.g. ICAR).")
    parser.add_argument("--source-reference", type=str, default=None, help="Document citation title.")
    parser.add_argument("--crop", type=str, default=None, help="Applicable crop name.")
    parser.add_argument("--condition", type=str, default=None, help="Relevant disease, pest, or stress.")
    parser.add_argument("--region", type=str, default=None, help="Region applicability.")
    parser.add_argument("--verified-date", type=str, default=None, help="YYYY-MM-DD last verified date.")
    parser.add_argument("--force", action="store_true", help="Re-embed even if file SHA-256 matches.")
    args = parser.parse_args()

    service = AgriKnowledgeService(settings=settings)
    if args.file is not None:
        meta = {
            k: v
            for k, v in {
                "source_name": args.source_name,
                "source_reference": args.source_reference,
                "applicable_crop": args.crop,
                "relevant_condition": args.condition,
                "region": args.region,
                "last_verified_date": args.verified_date,
            }.items()
            if v
        }
        result = service.ingest_file(args.file, doc_metadata=meta, force=args.force)
        print(json.dumps(result, indent=2))
        return 0

    summary = service.ingest_directory(args.dir, force=args.force)
    print(json.dumps(summary, indent=2))
    if summary["files_found"] == 0:
        print(
            "\nNo .pdf, .docx, or .txt advisory files found. "
            f"Place verified ICAR/KVK/university files inside {args.dir} and re-run this script.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
