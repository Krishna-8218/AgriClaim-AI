# Verified Agricultural Knowledge Documents Directory

Place **real, verified agricultural advisories and crop-protection guides** here (`.pdf`, `.docx`, or `.txt`) before running agricultural ingestion.

Accepted authoritative sources include:
- ICAR (Indian Council of Agricultural Research) advisories
- State Agricultural Universities (SAUs) extension bulletins
- Krishi Vigyan Kendras (KVK) field guides
- Official State / Central Government crop protection recommendations and approved label advisories

> **Important:** No fabricated agronomy guides or unverified chemical pesticide dosages are bundled by default. When no verified documents match a crop and condition, AgriClaim AI's **AI Crop Doctor** clearly states that verified chemical guidance is unavailable, avoids inventing chemical dosages, and recommends KVK / agricultural officer consultation.

## Metadata Manifest (Optional `metadata.json`)
You may place a `metadata.json` file alongside your documents mapping each filename to verified provenance metadata:
```json
{
  "icar_maize_blight_2025.pdf": {
    "source_name": "ICAR - Indian Institute of Maize Research",
    "source_reference": "ICAR Maize Crop Protection Bulletin (2025)",
    "applicable_crop": "maize",
    "relevant_condition": "northern leaf blight",
    "region": "India",
    "last_verified_date": "2025-11-15"
  }
}
```

## Run Ingestion
From `AgriClaim-AI/backend/`:
```powershell
& "D:\main\all_projects\Resume_Project1\AgriClaim-AI\.venv\Scripts\python.exe" scripts/ingest_agri_knowledge.py --dir ..\agricultural_knowledge
```
