import re

import pandas as pd
from llama_index.core import SQLDatabase
from llama_index.core.query_engine import NLSQLTableQueryEngine
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

READ_ONLY_PREFIXES = ("select", "with", "show", "explain")


def validate_read_only_sql(sql: str) -> bool:
    normalized = re.sub(r"^\s*(--[^\n]*(?:\n|$))*", "", sql, flags=re.IGNORECASE).strip().lower()
    return bool(normalized) and normalized.startswith(READ_ONLY_PREFIXES)


def inspect_database(connection_string: str) -> tuple[list[str], str | None]:
    try:
        engine = create_engine(connection_string, pool_pre_ping=True)
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
            ))
            return [row[0] for row in rows], None
    except SQLAlchemyError as exc:
        return [], str(exc)


def execute_read_only(connection_string: str, sql: str) -> tuple[pd.DataFrame | None, str | None]:
    if not validate_read_only_sql(sql):
        return None, "Only read-only SELECT, WITH, SHOW, and EXPLAIN statements are allowed."
    try:
        engine = create_engine(connection_string, pool_pre_ping=True)
        with engine.connect() as connection:
            result = connection.execute(text(sql))
            return pd.DataFrame(result.fetchall(), columns=list(result.keys())), None
    except SQLAlchemyError as exc:
        return None, str(exc)


def text_to_sql(connection_string: str, question: str, table_names: list[str] | None = None):
    engine = create_engine(connection_string, pool_pre_ping=True)
    database = SQLDatabase(engine, include_tables=table_names)
    engine_query = NLSQLTableQueryEngine(sql_database=database)
    response = engine_query.query(question)
    metadata = getattr(response, "metadata", {}) or {}
    sql = metadata.get("sql_query") or metadata.get("sql") or ""
    if not sql:
        match = re.search(r"(?is)\b(SELECT|WITH|SHOW|EXPLAIN)\b.*?(?:;|$)", str(response))
        sql = match.group(0).strip() if match else ""
    return str(response), sql
