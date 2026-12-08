# Local RAG and Text-to-SQL

A Dockerized Streamlit application for querying uploaded PDFs and PostgreSQL using Ollama-hosted open-source models.

## Run

1. Install Ollama and download at least one chat model and embedding model:

   ```bash
   ollama pull llama3.2
   ollama pull nomic-embed-text
   ```

2. Optionally copy `.env.example` to `.env` and customize PostgreSQL credentials.

3. Start the application:

   ```bash
   docker compose up --build
   ```

4. Open `http://localhost:8501`.

## Features

- Dynamic Ollama chat and embedding model discovery.
- PDF upload and persistent ChromaDB storage.
- Table-aware Markdown extraction with PyMuPDF4LLM.
- Retrieval-augmented document answers with source context.
- PostgreSQL Text-to-SQL generation for public tables.
- Generated SQL restricted to read-only statements.

## PostgreSQL

The Compose stack creates a persistent `postgres` service. `rag-app` connects to it internally at:

```text
postgresql+psycopg://raguser:ragpassword@postgres:5432/ragdb
```

PostgreSQL credentials and the database name can be changed through `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` in `.env`. For production, replace the example password and use a PostgreSQL role with only the permissions the application needs.

To connect to PostgreSQL from the host, use `localhost:5432`. To connect from another container, use the service name `postgres`.

## License

GPL-3.0
