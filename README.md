# Clinical decision support

College-scale RAG CDSS. PubMed supplies cited passages. PrimeKG supplies the symptom, disease, and drug graph. The MIMIC-IV demo supplies a 100-patient chart. Unsupported claims stay in the answer with a visible flag.

## Setup

```bash
python -m venv .venv
source .venv/Scripts/activate  # Git Bash on Windows
pip install -r requirements.txt
cp .env.example .env
```

Put the MIMIC-IV demo 2.2 hosp tables under `data/mimic-iv-demo/`. The reader finds `patients.csv` or `patients.csv.gz` in any subfolder.

## Run order

```bash
# 1) Start the FastAPI backend
uvicorn cdss.api:app --app-dir src --reload

# 2) Start the Next.js frontend (in a separate terminal)
cd web
npm install
npm run dev
```

Open the clinician UI at `http://127.0.0.1:3000`. The original static page remains available at `http://127.0.0.1:8000` when using uvicorn.

```bash
python scripts/ingest_pubmed.py
python scripts/build_index.py
python scripts/ask.py "treatment considerations in sepsis with kidney injury"
python scripts/load_graph.py
python scripts/ingest_nice.py
python scripts/ingest_statpearls.py
python scripts/ask.py --subject-id 10000032
python scripts/eval_pubmedqa.py
```

`ingest_pubmed.py` defaults to the checked-in corpus: the excerpt for the rehearsed case in `data/pubmed_demo.jsonl` followed by `data/pubmed_5000.jsonl`, in file order. It takes up to `PASSAGE_CAP` passages (500 by default). To use the diagnosis-filtered MedRAG stream instead, run `python scripts/ingest_pubmed.py --source stream --cap 5000`; it uses local `data/pubmed/chunk/` files if present and does not download the full corpus. Rebuild the index after changing the corpus.

Run `python scripts/ingest_pubmed.py --source clinical` to add a small supplement of PubMed abstracts for procedure-related vascular injury, venous thrombosis, heart failure, atrial fibrillation, pneumonia, and acute kidney injury in cirrhosis. It writes a separate passage file using public PubMed IDs; patient records and consult questions are not sent to PubMed. Then rebuild the index.

`load_graph.py` downloads PrimeKG nodes and edges, writes the clinical slice, and loads Neo4j when `NEO4J_PASSWORD` is set.

`ingest_nice.py` needs `NICE_API_KEY`. `ingest_statpearls.py` reads `data/statpearls/chunk/*.jsonl` or `data/statpearls/raw/*.txt`. Rebuild the index after either one.

At startup, FastAPI loads the FAISS index, passage metadata, and PrimeKG names, and initializes the Neo4j and LLM clients when configured. The clients connect when first used. Stop FastAPI before rebuilding the index, then restart it to load the new files. Restart it after regenerating the PrimeKG slice as well so it reloads the graph names.

## Enable clinician next-step suggestions

In your local `.env`, set `LLM_API_KEY`, `LLM_BASE_URL` (the provider's OpenAI-compatible API URL), and `LLM_MODEL` (the provider's model ID). Restart FastAPI and run a demo consult through the browser or `python scripts/ask.py`. The browser should show **Suggested next steps** with numbered, cited suggestions. The model receives the question and demo chart summary along with retrieved context.

Each suggestion is checked against the specific literature passage it cites. Unverified suggestions appear only in the evidence-check panel. If no suggestions pass, the UI reports that the retrieved literature did not support any. With no API key, the browser shows **Evidence excerpts** instead.

The consult searches up to 20 candidates per question or diagnosis, filters by terminology overlap, and keeps up to the requested number of passing passages. If no passage passes, the app returns **No relevant evidence found** without calling the LLM. This filter can miss relevant passages written with different terminology; it is not a clinical relevance score.

Selecting a patient does not prefill a question. **Focus on …** fills an editable question for one diagnosis using search-friendly wording. Chart-only consults use the same wording to search the first three diagnoses separately. **Load example** still loads the rehearsed question and its demo chart together.

### Rehearse the demo consult

If Neo4j needs to be populated, run `python scripts/load_graph.py --from-slice` to import the bundled clinical slice.

1. Start FastAPI and Next.js. For OpenRouter use `LLM_BASE_URL=https://openrouter.ai/api/v1` and `LLM_MODEL=openai/gpt-4o-mini` with your key.
2. Select MIMIC demo subject `10000032` and ask: **Which hemodynamic measures did the systematic review report when evaluating response to pulmonary arterial hypertension therapy in moderate to severe portopulmonary hypertension?** This is a literature question alongside a demo chart, not an assertion that the patient has that diagnosis.
3. Follow a suggestion's citation to the evidence panel. Expand **Show supporting passage** and check the measures against PubMed PMID `36467076`.
4. Open **Chart medication check** and look for the morphine–trazodone graph edge. The expected status is **PrimeKG check incomplete** because some chart medication names are unmatched. General disease contraindications appear separately.
5. Wait for FastAPI to log **Local models ready**, or check `http://127.0.0.1:8000/health`. Startup loads and warms the MedCPT query encoder and DeBERTa verifier; the article encoder is loaded when building the index. `/health` confirms API startup, rather than checking FAISS, Neo4j, or OpenRouter. Time the run on the presentation machine and save a successful result as a backup.

Run `python scripts/eval_consults.py --url http://127.0.0.1:3000/api/consult` for a live smoke evaluation of the demo, weak-coverage, and out-of-scope cases. It checks citation provenance, whether suggestions were withheld, and the demo medication result. The three cases are a regression check for the presentation, not a benchmark of clinical accuracy. `scripts/eval_pubmedqa.py` remains the separate retrieval/NLI benchmark.
