# TigerTrack RAG — sprint 1 (LangChain)

Extract approved catalog sections, build an embedding index, and retrieve candidate evidence. This package adds files only; it does not replace the orchestrator, transfer service, baseline, or either UI.

## Install

Copy the contents of this package into the TigerTrack repository root (merge the `src` directory; do not replace it). Activate the existing venv. Install `python -m pip install -r requirements-rag.txt`. Existing TigerTrack requirements must also be installed. To consolidate later, add these requirements to the main requirements file.

## LangChain implementation

- `Document` represents each page with catalog metadata.
- `RecursiveCharacterTextSplitter` produces overlapping chunks with source metadata.
- `GoogleGenerativeAIEmbeddings` embeds documents and queries with separate retrieval task types.
- LCEL (`RunnableLambda` composition) connects query embedding to cosine ranking.
- NumPy stores vectors persistently; strict year/type prefiltering remains custom Python. No Chroma or agent is required.

Replace the earlier RAG files with this revision and rerun extraction and indexing; old v1 indices are rejected. Keep your existing CSV and PDFs. No changes to the baseline, parser, orchestrator, transfer service or UI are included.

Before installing, optionally resolve dependencies without changing the environment: `python -m pip install --dry-run -r requirements-rag.txt`. After installation, run `python -m pip check` and the offline tests below. If installation fails, do not force incompatible dependencies.

## Prepare the catalog manifest

Use your existing `catalog_sections.csv` with columns `catalog_year`, `source_file`, `start_page`, `end_page`, `document_type`, `program`, `section`. No conversion is required. Place it in `data/raw/catalogs/catalog_sections.csv` (the default) or pass its actual path with `--manifest`. CSV is read as UTF-8, including Excel's UTF-8 BOM. An optional `.xlsx` manifest is still supported with `--sheet` if needed. Put PDFs in `data/raw/catalogs` or pass `--pdf-dir`. File names must match the manifest exactly.

The manifest may also contain an optional integer `pdf_page_offset` column. This is physical one-based PDF page minus printed catalog page. For example, if printed page 361 is physical PDF page 363, offset is +2. Verify per catalog, not globally. If the manifest uses physical pages already, use `--page-basis pdf`. If it uses printed page numbers, use `--page-basis printed` with explicit PDF page labels or verified offsets (including 0). Do not guess an offset.

## Preview (no API calls)

```powershell
python -m src.rag.ingest --manifest "data\raw\catalogs\catalog_sections.csv" --page-basis pdf --document-type degree_requirements --preview
```

Inspect the start and end passages for every section against the source PDFs, especially page headings, track tables, footnotes and page numbers. `--page-basis pdf` above assumes the sheet contains physical pages. Adjust if not. The preview does not write any index. Blank ranges are skipped with a warning, not guessed. Missing source PDFs, invalid ranges and empty extraction during ingestion are errors.

## Extract and index degree requirements only

```powershell
python -m src.rag.ingest --manifest "data\raw\catalogs\catalog_sections.csv" --page-basis pdf --document-type degree_requirements
python -m src.rag.index
```

The index command uses the Gemini embedding API via LangChain GoogleGenerativeAIEmbeddings; retrieval embeds the query via the same adapter. It uses `gemini-embedding-001`, 768 dimensions, batches of 16, and distinct retrieval document/query task types. It uses the existing `.env` API key. If the API fails, the prior completed index is not overwritten. Index rebuilds currently re-embed all selected chunks. Generated files under `data/processed/rag/` are already covered by the existing `data/` Git ignore rule.

## Retrieve

```powershell
python -m src.rag.retriever "What are the Data Analytics track requirements?" --catalog-year 2021-2022 --document-type degree_requirements --program "Information Systems" --k 8
python -m src.rag.retriever "What are the Data Analytics and AI track requirements?" --catalog-year 2026-2027 --document-type degree_requirements --program "Information Systems" --k 8
```

The year filter is mandatory. The optional document type, program and section filters are exact values from the manifest. Scores are cosine similarities, not probabilities or guarantees of correctness. No matching metadata returns `NO_INDEXED_COVERAGE`; otherwise `EVIDENCE_RETRIEVED` means candidate passages were found, not that the academic question was answered. For comparisons, retrieve each year separately. For broader degree lists, retrieval may need full section retrieval instead of top-k. This sprint does not resolve named courses or implement degree/prerequisite rules.

## Expand coverage later

After verifying the other manifest rows, rerun preview/extraction without `--document-type`, then rerun `python -m src.rag.index`. This replaces the complete index rather than appending duplicates. Missing page ranges remain explicitly recorded. Do not treat missing coverage as evidence that a requirement does not exist. Check PDF text extraction carefully: table reading order, footnotes and rules spanning pages may require specialized handling. No OCR is performed.

## Offline tests

```powershell
python -m unittest discover -s tests -p test_rag_pipeline.py -v
```

Synthetic tests use fake embeddings to verify PDF extraction, page offsets, missing-row handling, chunking, persistent index and year/type filtering. They also verify that an embedding failure leaves the previous index unchanged. They do not establish real embedding retrieval accuracy or actual Towson PDF extraction quality. Do not submit real student records to external APIs; use synthetic test records. No live Gemini call was performed during package preparation. This LangChain revision was syntax-checked, but its runtime tests could not be executed here because the sandbox could not install LangChain. Run the offline tests locally before previewing or indexing. Python 3.15 compatibility must be verified in your virtual environment.
