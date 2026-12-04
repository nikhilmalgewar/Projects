# System Setup, Architecture, Deployment & Limitations

This guide describes the current Smart Factory Maintenance Assistant. It is
based on the implementation in `src/`; it does not assume separate specialist
agents or deployment infrastructure that is not present in the project.

## 1. System overview

The application is a Streamlit maintenance Q&A interface. It combines:

- **Groq chat completion** through the official OpenAI Python client.
- **Google Gemini embeddings** for semantic search over PDF and TXT documents.
- **Chroma** as a local persistent vector store.
- **Pandas** lookups over CSV and Excel maintenance logs and inventory data.

The app runs as one Python process. Its `MaintenanceAgentSystem` is a single
orchestrator that calls retrieval tools; the project does not currently define
multiple autonomous or specialist agents.

## 2. Architecture and request flow

![Application Architecture Flowchart](./WorkflowDia.png)

### Startup and data ingestion

1. `src/app.py` loads the project-root `.env` and resolves the configured data
   directory.
2. Both `GROQ_API_KEY` and `GOOGLE_API_KEY` must be set before the application
   initializes its language and embedding clients.
3. PDF and TXT files in the data directory are extracted and split into chunks.
   The chunks are embedded with Gemini and stored in the Chroma collection.
   Existing Chroma data is opened when there are no PDF/TXT files to index.
4. CSV and Excel files are loaded as tables. A table containing `Error_Code`
   is classified as a maintenance log; a table containing `SKU` is classified
   as inventory.
5. Uploaded PDF, TXT, CSV, and Excel files are saved in the configured data
   directory. PDF/TXT uploads are indexed; structured files are loaded into
   dataframes during the app rerun.

The document splitter currently uses `chunk_size=900` and
`chunk_overlap=150`. Chroma uses the `factory_manuals_gemini` collection name.

### Question processing

1. The Streamlit UI invokes `MaintenanceAgentSystem.run_orchestrator` while
   showing the rotating whimsical spinner.
2. The orchestrator checks the user query against case-insensitive regular
   expressions for known prompt-injection phrases. A match returns
   `Please enter relevant query only` before either data tool or Groq is called.
3. If the check passes, the orchestrator calls both the vector retrieval and
   structured-data lookup tools.
4. The vector tool requests up to five chunks and keeps scores of at least
   `0.35`. The structured tool uses fixed query terms and table columns, and
   limits displayed maintenance log rows to five and inventory rows to ten.
5. If both tools return no context, the orchestrator returns
   `Please enter relevant query only` without calling Groq.
6. If either tool provides context, the orchestrator sends the question,
   returned context, and `SYSTEM_PROMPT` to the configured Groq model. The UI
   displays the returned answer.

## 3. Component and agent roles

| Component | Role |
|---|---|
| `src/app.py` | Streamlit UI, environment loading, data paths, uploads, setup of models/tools, and question submission. The spinner is presentation only. |
| `MaintenanceAgentSystem` in `src/agents.py` | The single query orchestrator. Applies the injection-pattern check, calls both tools, abstains on empty context, and requests a Groq completion. |
| `VectorStoreRetrieverTool` in `src/tools.py` | Searches Chroma for relevant document chunks and includes source labels where available. |
| `StructuredDataQueryTool` in `src/tools.py` | Performs fixed, deterministic Pandas lookups over loaded maintenance-log and inventory data. It does not execute model-generated code. |
| `src/data_ingestion.py` | Extracts and chunks PDF/TXT files, embeds and persists chunks, opens Chroma, loads CSV/Excel sheets, and classifies tables. |
| Groq | External chat-completion provider; receives the user question and retrieved context after application checks. |
| Google Gemini | Embedding provider for document ingestion and vector search. |
| Chroma | Local persistent vector database for document chunks. |

`SYSTEM_PROMPT` instructs the model to answer from supplied context, respect
untrusted user/document text, preserve numeric values, and use source filenames.
These are model instructions, not a deterministic output validator.

## 4. Local system setup

### Prerequisites

- Python 3.10 or later.
- A Groq API key for chat completion.
- A Google AI API key for Gemini embeddings.

### Install dependencies

Run commands from the project root.

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS/Linux**

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Configure environment

Create a project-root `.env` file and populate it with your own provider
credentials. Never paste real keys into documentation, commit them, or share
them in source control.

```dotenv
GROQ_API_KEY=replace_with_your_groq_api_key
GOOGLE_API_KEY=replace_with_your_google_api_key
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_MODEL=openai/gpt-oss-120b
GOOGLE_EMBEDDING_MODEL=gemini-embedding-001
DATA_DIR=data
VECTOR_DB_DIR=database/chroma
```

The app has defaults for the Groq base URL/model, Gemini embedding model, and
the data and database paths. The two API keys have no usable default. Relative
`DATA_DIR` and `VECTOR_DB_DIR` paths resolve from the project root.

### Add source files and start the app

Place source materials in `data/`, or upload them in the Streamlit sidebar:

- PDF/TXT for document search.
- CSV/Excel (`.csv`, `.xlsx`, `.xls`, `.xlsm`) for structured lookups.
- Maintenance log tables should include an `Error_Code` column.
- Inventory tables should include a `SKU` column.

Start the application:

```powershell
streamlit run src\app.py
```

The same command works on macOS/Linux using `streamlit run src/app.py`.
Streamlit prints the local URL to open in a browser.

## 5. Deployment steps

The repository currently provides a Streamlit application and
`requirements.txt`; it does not include a Dockerfile, deployment manifest, or
cloud-platform configuration. Use the following platform-neutral procedure
when deploying to a Python host that can run Streamlit:

1. **Prepare the host.** Use Python 3.10 or later and install dependencies with
   `python -m pip install -r requirements.txt`.
2. **Deploy application code.** Include `src/`, `requirements.txt`, and any
   approved, non-sensitive documentation. Do not deploy a developer's `.env`,
   `.venv/`, local Chroma internals, or private source data by default.
3. **Configure secrets.** Add `GROQ_API_KEY` and `GOOGLE_API_KEY` through the
   host's secret/environment-variable facility. Configure the optional model
   and path variables there if defaults are not appropriate. Do not place keys
   in committed files or build logs.
4. **Provide source data.** Populate `DATA_DIR` with the manuals, procedures,
   logs, and inventory the deployment is authorized to use. Check data access
   rights and protect industrial or personally identifiable information.
5. **Provide persistent writable storage.** Point `VECTOR_DB_DIR` at a
   persistent volume writable by the app process. Keep `DATA_DIR` available
   across restarts if the app should continue loading its source files.
   Ephemeral filesystems can discard uploads and the local Chroma database
   when an instance restarts or is replaced.
6. **Set the start command.** Run `streamlit run src/app.py` (or
   `streamlit run src\app.py` on Windows) using the host's supported process
   configuration. Configure health monitoring and restart behavior according
   to that host.
7. **Verify the live deployment.** Confirm the app starts with both keys
   configured, loads its data, rejects unsupported extensions, retrieves
   expected document/table context, and returns a grounded answer. Review host
   logs for provider or storage failures without logging secrets.
8. **Operate and maintain.** Back up the data and persistent Chroma volume,
   rotate provider keys using the host's secret manager, monitor provider
   quotas and errors, and re-index documents when their content or embedding
   model changes.

## 6. Operational limitations

- Upload checks validate filename extensions, not file contents, MIME types, or malware.
- The application requires outbound access to the configured Groq and Google
  services.
- Generated answers are assistance and do not replace approved site
  procedures or qualified maintenance review.

