# Insurance Policy Documents Directory

Place actual crop insurance policy documents here (`.pdf`, `.docx`, or `.txt`) before running ingestion.

> **Important:** No sample or fabricated insurance policy documents are included by default so the RAG assistant only answers from verified real policy documents you supply.

## Supported Formats
- `.pdf` (extracts text per page and preserves page numbers)
- `.docx` (extracts paragraphs, headings, tables, and explicit page breaks)
- `.txt` (extracts UTF-8/Latin-1 text and form-feed page breaks when present)

## Run Ingestion
From `AgriClaim-AI/backend/`:
```powershell
& "D:\main\all_projects\Resume_Project1\AgriClaim-AI\.venv\Scripts\python.exe" scripts/ingest_policies.py --dir ..\policy_documents
```
