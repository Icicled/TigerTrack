# TigerTrack

**Towson University Information Systems academic information assistant** · CIS 433 Generative AI team project

TigerTrack helps current and prospective Information Systems students find published major, track, Core and general degree requirements, current course descriptions and prerequisites, academic policies, and CCBC-to-Towson transfer equivalencies. It is a classroom research prototype, not an official degree audit, registration system or substitute for an academic advisor.

## Project objective

Evaluate whether retrieval-augmented generation (RAG) improves an LLM's factual accuracy, completeness and groundedness compared with a zero-shot baseline. The enhanced system retrieves original catalog passages and asks Gemini to interpret the evidence. Python selects and filters evidence, but does not calculate prerequisite or degree verdicts in the active academic path. A separate deterministic transfer tool is justified by the existing structured XLSX articulation dataset, including documented compound equivalencies.

Success is measured by comparable baseline/enhanced responses on a separate evaluation set, correct source retrieval and attribution, appropriate uncertainty and advising boundaries, and analysis of errors—not by an assumption that every answer is correct.

## 1. Installation (Windows PowerShell)

Prerequisites: Git (for cloning), Python 3.15 (the team's existing development environment), a Google Gemini API key, and internet access for API calls. Python/package compatibility should be checked on the target machine; the dependency ranges are not a fully locked environment.

From the directory where you want to keep the project:

```
git clone https://github.com/Icicled/TigerTrack.git
cd TigerTrack
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
```

If using the ZIP distribution, extract it and enter its `TigerTrack` directory instead of cloning. If you already have a working `.venv`, activate it and install the consolidated requirements rather than recreating it. Always execute the remaining commands from the repository root using the activated environment.

### API configuration

Create a Gemini API key at [Google AI Studio](https://aistudio.google.com/api-keys). Create `.env` in the repository root if it does not already exist:

```
notepad .env
```

Add the following line, replacing the placeholder with your own key:

```
GEMINI_API_KEY=your_api_key_here
```

Do not commit or share the real key. Use public or synthetic inputs only. 

## 2. Knowledge base and embedding index

| Source | Scope | Location |
| --- | --- | --- |
| Towson undergraduate catalogs | IS major, Core and general degree requirements for 2017–2018 through 2026–2027 | `data/raw/catalogs/` |
| Current catalog | Course descriptions, prerequisites, dedicated academic and transfer policy sections, 2026–2027 | Same catalog directory |
| CCBC transfer equivalencies | Provided structured workbook, sheet `EQInMyList` | `data/structured/CCBCTransferEquivalency.xlsx` |
| Catalog section manifest | Source file names, printed-page ranges, offsets, section boundaries and metadata | `data/manifests/catalog_sections.csv` |

Source catalogs are Towson University publications; obtain missing copies through the university's catalog archives and the original filenames listed in the manifest. Obtain the workbook from the project team/instructor-approved source. Confirm redistribution permissions before sharing the source PDFs, workbook, extracted passages or index outside the course. This repository does not assert a license for those documents. No student records are needed.

Historical degree coverage and current course coverage are deliberate: students can follow an older degree catalog while registering under current course requirements. Historical course descriptions are outside the indexed scope; a course missing from current evidence is not proof that it was discontinued. Explicitly historical policy questions may require clarification.

### Use an existing index or resume a checkpoint

The original corpus contains 3,353 chunks. The application uses `data/processed/rag/catalog_index.npz` (completed version-2 index). `catalog_index.partial.npz` is a resumable checkpoint, not a usable production index. If a matching final index exists, skip the build. If the matching chunks and checkpoint exist, resume rather than re-extracting:

```
python -m src.rag.index --batch-size 16 --batch-delay 15 --max-retries 8 --resume
```

A successful build writes the final index and removes the partial checkpoint. A quota error may require waiting until the provider resets its limit, then running the same command. Checkpoint identity includes a hash of the source chunk file: do not regenerate chunks, change the model or dimensions, or delete the checkpoint during a resume. Document and query embeddings use the same model with distinct retrieval task types. Query embeddings also consume quota.

### Build from source only when needed

If the chunk file is missing or you deliberately intend to rebuild, first obtain the source documents and manifest. Preview the selected printed-page sections, checking headings, tables, footnotes and offsets against the PDFs:

```
python -m src.rag.ingest --page-basis printed --preview
python -m src.rag.ingest --page-basis printed
python -m src.rag.index --batch-size 16 --batch-delay 15 --max-retries 8 --resume
```

The first command is a preview; the second writes `chunks.json`. Do not execute the second command over an in-progress matching checkpoint. If starting a genuinely different corpus, back up old chunks/index/checkpoint first. Extraction uses pypdf and LangChain documents/splitting, with specialized course-record parsing and explicit section boundaries; no OCR. The existing manifest is included in the source distribution. Inspect extraction warnings and verify page provenance before indexing.

## 3. Run the applications

Run from the repository root with the activated environment. Stop with Ctrl+C. Streamlit reports the local URL, typically `http://localhost:8501`.

| Application | Command | Purpose |
| --- | --- | --- |
| Baseline | `python -m streamlit run baseline_app.py` | Zero-shot comparison without catalog retrieval |
| Enhanced | `python -m streamlit run enhanced_app.py` | Grounded catalog RAG and structured transfer lookup |

The enhanced catalog path requires a completed index. Transfer lookup uses the workbook instead of vectors. Missing evidence is surfaced rather than replaced by archived rule-engine verdicts.

Optional direct retrieval diagnostic (one query embedding when matching metadata exists):

```
python -m src.rag.retriever "What are the Systems track requirements?" --catalog-year 2021-2022 --document-type is_major_requirements --program "Information Systems" --k 8
python -m src.rag.retriever "What are the prerequisites for CIS 368?" --catalog-year 2026-2027 --document-type course_descriptions --course-code "CIS 368" --k 4
```

## 4. System architecture and configuration

```
Question → local input guard → Gemini semantic safety / structured parser
    → orchestrator
        ├─ catalog request → metadata-filtered vector retrieval
        ├─ transfer request → structured XLSX lookup
        └─ boundary request → appropriate safety/advising response
    → Gemini grounded response generation (eligible requests)
    → lightweight output validation → resolve evidence IDs locally → Streamlit response + evidence
```

The parser resolves intent, course codes, track, supplied coursework and catalog context. Degree requirements use the applicable student's catalog; current course/policy information uses the latest indexed catalog. Mixed factual academic requests can intentionally retrieve from both contexts. Gemini interprets raw passages, alternatives, conditions and footnotes and cites the applicable source. Exact course-code filtering is evidence retrieval, not deterministic prerequisite evaluation. Missing evidence is surfaced; citations and similarity scores do not independently establish factual correctness.

| Component | Current source configuration |
| --- | --- |
| Baseline | `gemini-3.5-flash-lite` (fixed; `src/baseline.py`) |
| Structured parser | `gemini-3.5-flash-lite` (`src/request_parser.py`) |
| Response generator | `gemini-3.5-flash-lite` (`src/response_generator.py`) |
| Embeddings | `gemini-embedding-001`, 768 dimensions (`src/rag/config.py`); provider may report an alias in quota messages |
| General text chunks | Size 1,800, overlap 250; specialized course-record extraction |
| Retrieval | LangChain LCEL and NumPy cosine ranking after exact metadata filtering |
| Prompt engineering | Operating constraints, academic evidence instructions, dynamic few-shot examples (`student-friendly-v11-final`) |
| Memory | Optional local TinyDB conversation history; stateless mode available |

Retrieval limits: 4 chunks per target course; per degree year 16 major, 32 Core and 8 general degree chunks; policy requests 8 academic, 4 transfer, 4 general degree and 4 Core chunks. The audited 3,353-chunk corpus has maxima of 9 IS major, 30 Core and 7 general degree passages per catalog year. The revised degree caps cover those indexed counts, subject to matching metadata and successful retrieval. Truncation is reported as partial evidence. This is not proof of a complete degree audit or optimal retrieval. Larger degree prompts increase input-token usage; measure latency and accuracy during formal evaluation. Successful query embeddings are reused within a request for the same query. A policy topic is added to policy retrieval queries; mixed-purpose requests can have an additional distinct query embedding.

### Implementation and conversation context

`src/enhanced.py` is the enhanced backend; `src/academic_pipeline.py` handles academic evidence acquisition and fallback presentation. The parser (`contextual-v4`) uses structured intent and safety classification. Degree retrieval can narrow to major/track, Core or general-degree sections; missing scopes retain broad retrieval. Transfer lookup distinguishes direct, compound and comment-only candidates; a comment mentioning a course does not establish credit or applicability to another major.

Stateful enhanced chats use bounded academic context, not the entire transcript. Uncertain coursework is discarded rather than inferred. Safe acknowledgments and scope refusals may remain in local history without replacing the academic snapshot; safety-terminal turns are not persisted. Stateless mode is available for isolated evaluation. Conversation titles may be generated during the first eligible parser call; manual renames are preserved. Developer diagnostics expose routing, evidence, context and citation checks; they do not establish semantic correctness.

### Prompt assets

| Asset (relative to `prompts/`) | Role |
| --- | --- |
| `baseline_system.txt` | Zero-shot baseline system instruction |
| `enhanced/request_parser.txt` | Structured parsing and semantic safety classification |
| `enhanced/conversation_title.txt` | Optional first-turn title instructions |
| `enhanced/conversation_context.txt` | Follow-up context resolution |
| `enhanced/operating_constraints.txt` | Highest-priority response constraints |
| `enhanced/response_generation.txt` | Grounded reasoning, transfer and boundary response instructions |
| `enhanced/personality.txt` | Voice, presentation and student-friendly style |
| `enhanced/general_example.txt` | Always-included synthetic example |
| `enhanced/few_shot_examples.json` | Named synthetic examples selected dynamically by Python |

The enhanced generator assembles operating constraints, response generation instructions, then personality and selected fictional examples in that order. The parser appends conversation instructions only when appropriate. Schemas, example selection, safety controls and dynamic evidence assembly remain in Python. User text, retrieved evidence and conversation data remain separate from trusted system instructions.

Restart Streamlit after editing prompt assets. Required missing or malformed enhanced assets fail closed. Record the Git revision, parser and generator prompt versions, and actual model IDs for each evaluation. Current documented versions: `contextual-v4`, `student-friendly-v11-final`, `request-local-evidence-id-v2`.

### Evidence and output validation

Catalog evidence receives request-local IDs (S1, S2, etc.). Valid markers resolve to retrieved source filenames and pages locally; missing, malformed or unauthorized references generate visible nonblocking citation warnings. Empty/nontext responses and detected credential leakage remain blocking. For eligible simple single-document answers the renderer may consolidate verified references into a footer; multiple documents and warning-bearing or complex responses retain their original citations. Original reference counts remain available for evaluation. Consolidation can reduce claim-level citation precision; it is not a model accuracy improvement. Retrieved passages and valid IDs do not prove that a claim is entailed by the evidence.

## 5. Testing and evaluation

```
python -m unittest discover -s tests -v
python -m unittest discover -s evaluation/component_experiments -p "test_prompt_harness_offline.py" -v
python -m evaluation.component_experiments.input_guard_stress_test --strict
```

The November 27 cleanup verification reported 346 passing regression tests, two passing offline prompt tests and 100/100 correct guard decisions on the synthetic development stress set. These checks do not measure live answer accuracy or comprehensive safety.

```
python -m streamlit run evaluation/evaluation_builder.py
python -m streamlit run evaluation/evaluation_runner.py
```

The existing runner collects and grades baseline responses only; the paired enhanced evaluator remains future work. Both baseline and enhanced systems use Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`) for response generation in the standard application configuration. The baseline model is fixed, with no model-selection control. Holding the generation model constant reduces confounding from differences in model capability and allows evaluation of the collective effect of the system enhancements, not the individual contribution of each enhancement. Use identical independent questions and comparable context, and score against a shared reference rubric. Keep historical results under their original model IDs and exclude other-model results from the controlled comparison. Separate structured transfer from catalog RAG cases. Record accuracy, completeness, citation support, retrieval relevance and coverage, boundary behavior, latency, token usage and errors when available. Do not give reference answers to either model. A frozen copy is not necessarily an unseen holdout. See [evaluation/README.md](evaluation/README.md) for commands and protocol.

## 6. Repository map

```
TigerTrack/
├── README.md
├── requirements.txt
├── .gitignore
├── baseline_app.py
├── enhanced_app.py
├── prompts/
├── src/
│   ├── baseline.py
│   ├── enhanced.py
│   ├── academic_pipeline.py
│   ├── rag/
│   ├── transfer/
│   ├── memory/
│   └── ui/
├── data/
│   ├── raw/catalogs/             # Local source PDFs
│   ├── structured/               # Local transfer workbook
│   ├── manifests/                # Trackable section definitions
│   ├── processed/rag/            # Local chunks and index
│   └── local/                    # Private runtime data
├── evaluation/
│   ├── README.md
│   ├── evaluation_builder.py
│   ├── evaluation_runner.py
│   ├── datasets/
│   ├── component_experiments/
│   │   └── results/              # Historical component outputs
│   └── results/                  # Formal evaluation outputs
└── tests/
```

Local data, `.env`, environments, caches and generated evaluation outputs are excluded by Git. Empty ignored directories may not exist in a fresh clone; create them as needed (including `evaluation/results/` before collecting results). Obtain authorized data separately as described above. Review and explicitly include only permitted, sanitized research artifacts for submission. Historical retired implementations and development notes were preserved in an external backup and are not required at runtime.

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
