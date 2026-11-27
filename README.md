# TigerTrack

**Towson University Information Systems academic information assistant** · CIS 433 Generative AI team project

TigerTrack helps current and prospective Information Systems students find published major, track, Core and general degree requirements, current course descriptions and prerequisites, academic policies, and CCBC-to-Towson transfer equivalencies. It is a classroom research prototype, not an official degree audit, registration system or substitute for an academic advisor.

## Project objective

Evaluate whether retrieval-augmented generation (RAG) improves an LLM's factual accuracy, completeness and groundedness compared with a zero-shot baseline. The enhanced system retrieves original catalog passages and asks Gemini to interpret the evidence. Python selects and filters evidence, but does not calculate prerequisite or degree verdicts in the active academic path. A separate deterministic transfer tool is justified by the existing structured XLSX articulation dataset, including documented compound equivalencies.

Success is measured by comparable baseline/enhanced responses on a separate evaluation set, correct source retrieval and attribution, appropriate uncertainty and advising boundaries, and analysis of errors—not by an assumption that every answer is correct.

## 1. Installation (Windows PowerShell)

Prerequisites: Git (for cloning), Python 3.15 (the team's existing development environment), a Google Gemini API key, and internet access for API calls. Python/package compatibility should be checked on the target machine; the dependency ranges are not a fully locked environment.

From the directory where you want to keep the project:

```powershell
git clone https://github.com/Icicled/TigerTrack.git
cd TigerTrack
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
```

If using the ZIP distribution, extract it and enter its `TigerTrack` directory instead of cloning. If you already have a working `.venv`, activate it and install the consolidated requirements rather than recreating it. Always execute the remaining commands from the repository root using the activated environment.

### API configuration

Create a Gemini API key at [Google AI Studio](https://aistudio.google.com/api-keys). Copy the example configuration only if `.env` does not already exist:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Set `GEMINI_API_KEY=your_api_key_here` in `.env`. Never commit, print, or share the real key. Do not use real student records in prompts or tests.

Optional live API smoke test (one generation request, using the model configured in `test_gemini.py`):

```powershell
python test_gemini.py
```

An unavailable model or exhausted quota can fail the smoke test without indicating a local installation problem. Check the selected model and quota in AI Studio.

## 2. Knowledge base and embedding index

| Source | Scope | Location |
| --- | --- | --- |
| Towson undergraduate catalogs | IS major, Core and general degree requirements for 2017–2018 through 2026–2027 | `data/raw/catalogs/` |
| Current catalog | Course descriptions, prerequisites, dedicated academic and transfer policy sections, 2026–2027 | Same catalog directory |
| CCBC transfer equivalencies | Provided structured workbook, sheet `EQInMyList` | `data/raw/transfer/CCBCTransferEquivalency.xlsx` |
| Catalog section manifest | Source file names, printed-page ranges, offsets, section boundaries and metadata | `data/manifests/catalog_sections.csv` |

Source catalogs are Towson University publications; obtain missing copies through the university's catalog archives and the original filenames listed in the manifest. Obtain the workbook from the project team/instructor-approved source. Confirm redistribution permissions before sharing the source PDFs, workbook, extracted passages or index outside the course. This repository does not assert a license for those documents. No student records are needed.

Historical degree coverage and current course coverage are deliberate: students can follow an older degree catalog while registering under current course requirements. Historical course descriptions are outside the indexed scope; a course missing from current evidence is not proof that it was discontinued. Explicitly historical policy questions may require clarification.

### Use an existing index or resume a checkpoint

The original corpus contains 3,353 chunks. The application uses `data/processed/rag/catalog_index.npz` (completed version-2 index). `catalog_index.partial.npz` is a resumable checkpoint, not a usable production index. If a matching final index exists, skip the build. If the matching chunks and checkpoint exist, resume rather than re-extracting:

```powershell
python -m src.rag.index --batch-size 16 --batch-delay 15 --max-retries 8 --resume
```

The uploaded snapshot contained 2,976 of 3,353 vectors; your current local progress may be newer. A successful build writes the final index and removes the partial checkpoint. A quota error may require waiting until the provider resets its limit, then running the same command. Checkpoint identity includes a hash of the source chunk file: do not regenerate chunks, change the model or dimensions, or delete the checkpoint during a resume. Document and query embeddings use the same model with distinct retrieval task types. Query embeddings also consume quota.

### Build from source only when needed

If the chunk file is missing or you deliberately intend to rebuild, first obtain the source documents and manifest. Preview the selected printed-page sections, checking headings, tables, footnotes and offsets against the PDFs:

```powershell
python -m src.rag.ingest --page-basis printed --preview
python -m src.rag.ingest --page-basis printed
python -m src.rag.index --batch-size 16 --batch-delay 15 --max-retries 8 --resume
```

The first command is a preview; the second writes `chunks.json`. Do not execute the second command over an in-progress matching checkpoint. If starting a genuinely different corpus, back up old chunks/index/checkpoint first. Extraction uses pypdf and LangChain documents/splitting, with specialized course-record parsing and explicit section boundaries; no OCR. The existing manifest is included in the source distribution. Inspect extraction warnings and verify page provenance before indexing.

## 3. Run the applications

Run one command at a time; stop with Ctrl+C. Streamlit displays the local URL, typically `http://localhost:8501`.

| Application | Command | Purpose |
| --- | --- | --- |
| Baseline | `python -m streamlit run baseline_app.py` | Zero-shot comparison without catalog retrieval |
| Fully enhanced | `python -m streamlit run enhanced_llm_app.py` | Primary Gemini RAG system and structured transfer tool |
| Evidence diagnostic | `python -m streamlit run enhanced_app.py` | Inspect retrieved evidence without final Gemini academic generation; not a standalone simple-RAG experimental arm |

The enhanced app requires the completed index for catalog answers. It reports unavailable/insufficient evidence instead of silently using the partial index or falling back to archived degree/prerequisite verdicts. Transfer lookup uses the workbook rather than document vectors.

Optional direct retrieval diagnostic (one query embedding when matching metadata exists):

```powershell
python -m src.rag.retriever "What are the Systems track requirements?" --catalog-year 2021-2022 --document-type is_major_requirements --program "Information Systems" --k 8
python -m src.rag.retriever "What are the prerequisites for CIS 368?" --catalog-year 2026-2027 --document-type course_descriptions --course-code "CIS 368" --k 4
```

## 4. System architecture and configuration

```text
Question → local input guard → Gemini semantic safety / structured parser
    → orchestrator
        ├─ catalog request → metadata-filtered vector retrieval
        ├─ transfer request → structured XLSX lookup
        └─ boundary request → appropriate safety/advising response
    → Gemini grounded response generation (eligible requests)
    → lightweight output validation → Streamlit response + evidence
```

The parser resolves intent, course codes, track, supplied coursework and catalog context. Degree requirements use the applicable student's catalog; current course/policy information uses the latest indexed catalog. Mixed factual academic requests can intentionally retrieve from both contexts. Gemini interprets raw passages, alternatives, conditions and footnotes and cites the applicable source. Exact course-code filtering is evidence retrieval, not deterministic prerequisite evaluation. Missing evidence is surfaced; citations and similarity scores do not independently establish factual correctness.

| Component | Current source configuration |
| --- | --- |
| Baseline | `gemini-3.8-flash` default; selectable `gemini-3.5-flash-lite` and `gemini-3.6-flash` (`src/baseline.py`) |
| Structured parser | `gemini-3.5-flash-lite` (`src/request_parser.py`) |
| Response generator | `gemini-3.5-flash-lite` (`src/response_generator.py`) |
| Embeddings | `gemini-embedding-001`, 768 dimensions (`src/rag/config.py`); provider may report an alias in quota messages |
| General text chunks | Size 1,800, overlap 250; specialized course-record extraction |
| Retrieval | LangChain LCEL and NumPy cosine ranking after exact metadata filtering |
| Prompt engineering | Operating constraints, academic evidence instructions, dynamic few-shot examples (`student-friendly-v7-rag`) |
| Memory | Optional local TinyDB per enhanced mode; stateless mode available |

Initial retrieval limits: 4 chunks per target course; per degree year 16 major, 6 Core and 6 general degree chunks; policy requests 8 academic, 4 transfer, 4 general degree and 4 Core chunks. Successful query embeddings are reused within the request for the same query. These are starting settings, not validated optimal values. Core and general requirements may be truncated by top-k.

## 5. Testing and evaluation

### Offline regression tests

```powershell
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p "test_rag_first.py" -v
python -m unittest discover -s tests -p "test_catalog_temporal_routing.py" -v
python -m unittest discover -s evaluation -p "test_prompt_harness_offline.py" -v
```

These tests check behavior with controlled fixtures/mocks, not live Gemini reasoning quality. The retired deterministic degree and prerequisite engines are not active execution modes. Historical prerequisite source, encoded rules and tests are archived under `archive/retired_rule_engines/`; historical degree tests are under `archive/legacy_tests/`. These are development records, not standalone runnable suites. The read-only course lookup utility remains for source audits and controlled memory test fixtures. Previously saved presentation records can still be displayed without running the old engines. Historical synthetic response examples and the prior prompt evaluation harness are retained unchanged for reproducibility.

### Academic evaluation

```powershell
python -m streamlit run evaluation/evaluation_builder.py
python -m streamlit run evaluation/evaluation_runner.py
```

The builder manages working/frozen test cases. The existing runner collects and grades **baseline** responses only. A separate simple-RAG arm and a complete enhanced academic evaluation runner are not implemented in this snapshot. For a fair final comparison, use the same underlying generation model (select Gemini 3.5 Flash-Lite in the baseline), identical held-out questions and student context, and the same scoring rubric; record actual model IDs, configuration, commit and API errors. Do not expose expected answers to the models. Keep development and final held-out questions separate. Use the fully enhanced app for live paired testing until an enhanced runner is available.

Evaluate factual accuracy, completeness, groundedness/citation support, appropriate uncertainty and safety; record latency/cost where feasible. Inspect retrieval separately for correct catalog year, relevant section and sufficient supporting evidence. Record representative successes and failures and distinguish retrieval failures from reasoning failures with adequate evidence. Structured transfer cases should be identified separately from RAG-only academic cases. Unit-test success is not a measured RAG improvement.

### Prompt assets and editing

All static model instructions are stored under `prompts/`. The baseline retains its existing filename; the enhanced model uses the following assets:

| Asset (relative to `prompts/`) | Role |
| --- | --- |
| `baseline_system.txt` | Zero-shot baseline system instruction |
| `enhanced/request_parser.txt` | Structured parsing and semantic safety classification |
| `enhanced/conversation_context.txt` | Follow-up context resolution |
| `enhanced/operating_constraints.txt` | Highest-priority response constraints |
| `enhanced/response_generation.txt` | Grounded reasoning, transfer and boundary response instructions |
| `enhanced/personality.txt` | Voice, presentation and student-friendly style |
| `enhanced/general_example.txt` | Always-included synthetic example |
| `enhanced/few_shot_examples.json` | Named synthetic examples selected dynamically by Python |

The enhanced generator assembles operating constraints, response generation instructions, then personality and selected fictional examples in that order. The parser appends conversation instructions only when appropriate. Schemas, example selection, safety controls and dynamic evidence assembly remain in Python. User text, retrieved evidence and conversation data remain separate from trusted system instructions.

Edit these UTF-8 assets locally and restart the Streamlit process (enhanced assets are loaded at module import). Preserve example keys and valid JSON syntax. Missing, blank or malformed required enhanced assets are errors, not permission to send a weaker prompt. Treat prompts as trusted project configuration, never as user-uploaded data. Commit prompt changes and record the Git revision and prompt version used for each formal evaluation; increment `PROMPT_VERSION` in `src/response_examples.py` for behavioral revisions. This extraction preserves the existing prompt wording and version.

### Safety and prompt experiments

```powershell
python -m evaluation.input_guard_stress_test --strict
python -m evaluation.input_guard_stress_test --dataset evaluation/input_guard_holdout_cases.json --strict
python evaluation/test_prompt_constraints.py
python evaluation/test_prompt_constraints.py --arms A B --repeats 3 --live
python evaluation/test_prompt_constraints.py --arms C --live
```

The prompt harness defaults to dry run. A removes the dedicated operating constraints; B retains them; C exercises the protected pipeline. A/B use synthetic fixtures, not live catalog retrieval; C is a descriptive comparison, not a controlled ablation. Default random seed: 433. Live commands use API quota. Review `evaluation/results/<UTC timestamp>/metadata.json`, `raw.jsonl` and `review.csv` before sharing. Existing results are historical snapshots of the then-current prompt configuration; do not treat them as evaluations of the revised RAG system. The supplied diagnostic cases are not automatically unseen holdout cases after tuning. See `evaluation/README.md` for the scoring protocol and existing evaluation materials.

## 6. Repository map

```text
TigerTrack/
├── README.md                   # Setup, usage, design, evaluation and safety
├── requirements.txt            # All runtime dependencies
├── .env.example / .gitignore
├── baseline_app.py             # Baseline Streamlit entry point
├── enhanced_app.py             # Evidence diagnostic
├── enhanced_llm_app.py         # Fully enhanced RAG application
├── test_gemini.py              # Optional live API smoke test
├── prompts/                    # Baseline and enhanced prompt assets
├── src/                        # Parser, orchestrator, safeguards and generation
│   ├── rag/                    # Ingestion, embeddings, retrieval and source audits
│   ├── transfer/               # XLSX lookup / equivalency service
│   ├── memory/                 # Local conversation storage
│   └── ui/                     # Shared Streamlit presentation
├── data/
│   ├── raw/                    # Source catalogs and workbook (local)
│   ├── manifests/              # Catalog section definitions
│   ├── processed/rag/          # Extracted chunks and index/checkpoint (local)
│   └── local/memory/           # Created at runtime; never commit histories
├── tests/                      # Offline regression suite
├── evaluation/                 # Datasets, tools and historical results
└── archive/                    # Historical development notes and retired engines/tests
```

Historical setup/patch notes are consolidated in `archive/DEVELOPMENT_HISTORY.md`; they describe earlier versions and are not current installation instructions. Do not reapply old patches to this snapshot. Retired rule-engine modules are outside the active source tree.

Generated data and local evaluation outputs are ignored by Git by default. The manifest is no longer hidden by a blanket `data/` ignore rule. Review and explicitly add only permitted, sanitized evaluation artifacts for submission; do not publish conversation histories or unreviewed model output. The ZIP snapshot omits local memory and Git metadata.

## 7. Responsible use and limitations

- Use synthetic coursework, public catalog text and instructor-approved data only. Do not submit private identifiers, actual student records, credentials or sensitive information to external AI services.
- Local input checks and semantic classification provide layered safeguards; the output validator checks certain objective failures such as credential leakage and citation references, not semantic truth. No security or hallucination guarantee is implied.
- The assistant explains published requirements but does not choose a student's courses, construct a personal semester schedule, approve substitutions or determine official eligibility. Consult the assigned advisor/department for individual decisions.
- Current course information may differ from historical requirements; discontinued/renumbered courses, unavailable evidence and institutional exceptions require verification. Catalog text extraction and model reasoning can fail.
- Local optional conversation history is not an institutional record system; delete or reset it in the interface as needed. TinyDB is designed for this local classroom prototype, not multi-user production deployment. Gemini calls request `store=False` where implemented; provider data handling is governed by provider terms.
- API quotas, latency, model availability and dependencies affect reproducibility. Before deployment, review data permissions, privacy controls, authentication, access control, monitoring, accessibility and periodic catalog updates.

## 8. CIS 433 submission and references

The course requires reproducible source code, baseline and enhanced systems, documented data and permissions, prompt/model configuration, a separate evaluation set, scoring rubric, raw results and summaries, error analysis, responsible-use discussion, team contribution table and AI-use disclosure. The final report is approximately 6–8 pages excluding references/appendices; presentation and demonstration are 10 minutes followed by approximately 3 minutes of questions. Team members must document their own verified contributions; this README does not invent names, scores, permissions or completed evaluations.

Primary references: Towson University undergraduate catalogs (2017–2018 through 2026–2027), supplied CCBC articulation workbook, CIS 433 Team Project Requirement and Proposal Task, [Google Gemini API](https://ai.google.dev/gemini-api/docs), [LangChain](https://docs.langchain.com/), [Streamlit](https://docs.streamlit.io/), [pypdf](https://pypdf.readthedocs.io/) and [TinyDB](https://tinydb.readthedocs.io/). Record exact dependency versions from the final evaluation environment (`python -m pip freeze`) and review generated code/documentation before submission. Disclose the generative AI assistance used in development and evaluation in the final report.
