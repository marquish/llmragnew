import streamlit as st

from llama_index.core import SQLDatabase, VectorStoreIndex
from llama_index.core.query_engine import NLSQLTableQueryEngine, RouterQueryEngine
from llama_index.core.tools import QueryEngineTool, ToolMetadata

from src.config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    DEFAULT_CONNECTION_STRING,
    OLLAMA_BASE_URL,
    PDF_DIR,
)
from src.models import list_ollama_models
from src.rag import (
    answer_from_documents,
    configure_models,
    get_vector_store,
    index_pdfs,
    reset_vector_index,
)
from src.sql import execute_read_only, inspect_database, text_to_sql

st.set_page_config(page_title="Local RAG & Text-to-SQL", layout="wide")
st.title("Local RAG & Text-to-SQL")

if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.header("Models")
    base_url = st.text_input("Ollama URL", value=OLLAMA_BASE_URL)
    chat_models, embedding_models, model_error = list_ollama_models(base_url)

    if model_error:
        st.warning(model_error)

    llm_name = st.selectbox("Chat model", options=chat_models, index=0 if chat_models else None)
    embedding_name = st.selectbox(
        "Embedding model",
        options=embedding_models or ["nomic-embed-text"],
        index=0,
    )

    st.header("Documents")
    uploads = st.file_uploader("Upload PDF files", type=["pdf"], accept_multiple_files=True)

    if st.button("Index PDFs", type="primary", disabled=not uploads):
        saved_paths = []
        for upload in uploads:
            destination = PDF_DIR / upload.name
            destination.write_bytes(upload.getvalue())
            saved_paths.append(destination)
        with st.spinner("Extracting tables and indexing PDFs..."):
            try:
                count = index_pdfs(saved_paths, CHROMA_DIR, COLLECTION_NAME)
                st.success(f"Indexed {count} document nodes.")
            except Exception as exc:
                st.error(f"Indexing failed: {exc}")

    if st.button("Clear PDF index"):
        try:
            reset_vector_index(CHROMA_DIR, COLLECTION_NAME)
            st.success("PDF vector index cleared.")
        except Exception as exc:
            st.error(f"Could not clear index: {exc}")

    st.header("PostgreSQL")
    connection_string = st.text_input(
        "SQLAlchemy connection string",
        value=DEFAULT_CONNECTION_STRING,
        type="password",
    )

    tables = []
    selected_tables = []
    if st.button("Test connection"):
        if not connection_string:
            st.warning("Enter a PostgreSQL connection string.")
        else:
            tables, error = inspect_database(connection_string)
            if error:
                st.error(error)
            else:
                st.success(f"Connected. Found {len(tables)} public tables.")

    if connection_string:
        tables, table_error = inspect_database(connection_string)
        if table_error:
            st.caption("Database status unavailable.")
        elif tables:
            selected_tables = st.multiselect("Tables", tables, default=tables)

if llm_name and embedding_name:
    configure_models(base_url, llm_name, embedding_name)

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("sources"):
            with st.expander("Retrieved PDF sources"):
                for source in message["sources"]:
                    st.markdown(f"**{source['file_name']}**")
                    st.write(source["text"][:1800])
        if message.get("sql"):
            with st.expander("Generated SQL"):
                st.code(message["sql"], language="sql")
        if message.get("dataframe") is not None:
            with st.expander("SQL results"):
                st.dataframe(message["dataframe"], use_container_width=True)

prompt = st.chat_input("Ask across PDFs and PostgreSQL")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Routing your question..."):
            answer = ""
            sources = []
            sql = ""
            dataframe = None

            try:
                if llm_name and embedding_name:
                    configure_models(base_url, llm_name, embedding_name)

                from sqlalchemy import create_engine

                query_tools = []
                vector_answer, nodes = answer_from_documents(prompt, CHROMA_DIR, COLLECTION_NAME)
                if nodes:
                    sources = [
                        {
                            "file_name": node.node.metadata.get("file_name", "Unknown PDF"),
                            "text": node.node.get_content(),
                        }
                        for node in nodes
                    ]
                    vector_store, storage_context = get_vector_store(CHROMA_DIR, COLLECTION_NAME)
                    document_index = VectorStoreIndex.from_vector_store(vector_store, storage_context=storage_context)
                    document_engine = document_index.as_query_engine(similarity_top_k=5)
                    query_tools.append(QueryEngineTool(
                        query_engine=document_engine,
                        metadata=ToolMetadata(
                            name="pdf_documents",
                            description="Use for questions answered by uploaded PDF text or tables.",
                        ),
                    ))

                if connection_string:
                    engine = create_engine(connection_string, pool_pre_ping=True)
                    sql_database = SQLDatabase(engine, include_tables=selected_tables or None)
                    sql_engine = NLSQLTableQueryEngine(sql_database=sql_database)
                    query_tools.append(QueryEngineTool(
                        query_engine=sql_engine,
                        metadata=ToolMetadata(
                            name="postgresql_database",
                            description="Use for structured questions answered by PostgreSQL tables.",
                        ),
                    ))

                if not query_tools:
                    answer = "No indexed PDFs or accessible PostgreSQL tables are available."
                else:
                    router = RouterQueryEngine.from_defaults(
                        query_engine_tools=query_tools,
                        select_multi=True,
                    )
                    answer = str(router.query(prompt))

                if connection_string:
                    sql_answer, sql = text_to_sql(connection_string, prompt, selected_tables or None)
                    if sql:
                        dataframe, sql_error = execute_read_only(connection_string, sql)
                        if sql_error:
                            sql_answer = f"{sql_answer}\n\nSQL execution error: {sql_error}"

                st.markdown(answer)
                if sources:
                    with st.expander("Retrieved PDF sources"):
                        for source in sources:
                            st.markdown(f"**{source['file_name']}**")
                            st.write(source["text"][:1800])
                if sql:
                    with st.expander("Generated SQL"):
                        st.code(sql, language="sql")
                if dataframe is not None:
                    with st.expander("SQL results"):
                        st.dataframe(dataframe, use_container_width=True)
            except Exception as exc:
                answer = f"Query failed: {exc}"
                st.error(answer)

    st.session_state.messages.append({
        "role": "assistant",
        "content": answer,
        "sources": sources,
        "sql": sql,
        "dataframe": dataframe,
    })
