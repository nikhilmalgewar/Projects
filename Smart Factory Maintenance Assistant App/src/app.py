import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import streamlit as str_lit
from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from data_ingestion import (
    build_vector_store,
    load_local_dataframes,
    load_vector_store,
    load_documents_from_directory,
    process_unstructured_docs,
)
from tools import VectorStoreRetrieverTool, StructuredDataQueryTool
from agents import MaintenanceAgentSystem

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def project_path(variable: str, default: str) -> Path:
    path = Path(os.getenv(variable, default))
    return path if path.is_absolute() else PROJECT_ROOT / path


DATA_DIR = project_path("DATA_DIR", "data")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

str_lit.set_page_config(page_title="Smart Factory Preventive Maintenance System", layout="wide")
str_lit.title("Smart Factory Preventive Maintenance & SOP-Queries Agent")

ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".txt", ".csv", ".xlsx", ".xls", ".xlsm"}
WHIMSICAL_MESSAGES = [
    "Searching through files..",
    "Percolating thoughts..",
    "Booping the server nodes...",
    "Flibbertigibbeting through the files...",
    "Safeguards deployed. Ensuring the AI behaves...",
    "Consulting the Master...",
    "Assembling the brain cells...",
    "Polishing the answer...",
]


def run_with_whimsical_spinner(agent_system, user_query: str, placeholder) -> str:
    """Run the query while cycling through whimsical status messages."""
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(agent_system.run_orchestrator, user_query)
            message_index = 0
            while True:
                placeholder.markdown(
                    f"""
                    <div role="status" aria-live="polite"
                         style="display:flex;align-items:center;gap:0.65rem;padding:0.5rem 0;">
                      <span style="width:1rem;height:1rem;border:3px solid #d6d9e0;
                                   border-top-color:#6c63ff;border-radius:50%;
                                   animation:whimsy-spin 0.8s linear infinite;"></span>
                      <span style="color:#c65911;font-weight:bold;">{WHIMSICAL_MESSAGES[message_index]}</span>
                    </div>
                    <style>
                      @keyframes whimsy-spin {{ to {{ transform: rotate(360deg) }} }}
                    </style>
                    """,
                    unsafe_allow_html=True,
                )
                if result.done():
                    break
                time.sleep(0.8)
                message_index = (message_index + 1) % len(WHIMSICAL_MESSAGES)

        return result.result()
    finally:
        placeholder.empty()

DATA_DIR.mkdir(parents=True, exist_ok=True)

groq_api_key = GROQ_API_KEY
google_api_key = GOOGLE_API_KEY

if not groq_api_key or not google_api_key:
    str_lit.warning(
        "API credentials are not configured. Set GROQ_API_KEY and GOOGLE_API_KEY "
        "in the environment or .env file, then restart the app."
    )
else:
    embedding_model = GoogleGenerativeAIEmbeddings(
        model=os.getenv("GOOGLE_EMBEDDING_MODEL", "gemini-embedding-001"),
        google_api_key=google_api_key,
    )
    local_docs = load_documents_from_directory(str(DATA_DIR))
    vector_store = (
        build_vector_store(local_docs, embedding_model)
        if local_docs
        else load_vector_store(embedding_model)
    )

    # Structural File upload interfaces
    str_lit.sidebar.header("Upload Manuals, Logs, or Inventory Files")
    uploaded_files = str_lit.sidebar.file_uploader(
        "Note: PDF, TXT, CSV, or Excel files only",
        accept_multiple_files=True,
        type=sorted(extension.lstrip(".") for extension in ALLOWED_UPLOAD_EXTENSIONS),
    )

    if uploaded_files:
        unsupported_files = [
            file.name
            for file in uploaded_files
            if os.path.splitext(file.name)[1].lower() not in ALLOWED_UPLOAD_EXTENSIONS
        ]
        if unsupported_files:
            str_lit.sidebar.error(
                "Unsupported file type. Upload only PDF, TXT, CSV, or Excel files "
                "(.xlsx, .xls, .xlsm). Rejected: "
                + ", ".join(unsupported_files)
            )
        else:
            all_docs = []
            has_text_documents = False
            for file in uploaded_files:
                extension = os.path.splitext(file.name)[1].lower()
                file_path = DATA_DIR / file.name
                with open(file_path, "wb") as saved_file:
                    saved_file.write(file.getbuffer())

                if extension in {".pdf", ".txt"}:
                    has_text_documents = True
                    all_docs.extend(process_unstructured_docs(str(file_path)))

            if all_docs:
                vector_store = build_vector_store(all_docs, embedding_model)
                str_lit.sidebar.success("All set! Your files are processed and ready to search.")
            elif has_text_documents:
                str_lit.sidebar.error(
                    "No extractable text found in the uploaded PDF or TXT files."
                )
            else:
                str_lit.sidebar.success("Supported structured files uploaded.")

    # Instantiate Active Tools & System Core
    dfs = load_local_dataframes(str(DATA_DIR))
    
    vector_tool = VectorStoreRetrieverTool(vector_store)
    data_tool = StructuredDataQueryTool(dfs)
    agent_system = MaintenanceAgentSystem(groq_api_key=groq_api_key, vector_tool=vector_tool, data_tool=data_tool)

    has_uploaded_knowledge = (
        vector_store._collection.count() > 0
        or any(not dataframe.empty for dataframe in dfs.values())
    )

    str_lit.subheader("Ask me anything about FANUC Factory Manuals, Safety Procedures, Maintenance Logs, or Inventory")
    if not has_uploaded_knowledge:
        str_lit.info("Upload a PDF or TXT manual, safety procedure, maintenance log, or inventory file before asking a question.")
        user_input = None
    else:
        spinner_placeholder = str_lit.empty()
        user_input = str_lit.chat_input("Ask here!")

    if has_uploaded_knowledge and user_input:
        final_output = run_with_whimsical_spinner(
            agent_system, user_input, spinner_placeholder
        )
        str_lit.markdown("**Response:**")
        str_lit.write(final_output)
