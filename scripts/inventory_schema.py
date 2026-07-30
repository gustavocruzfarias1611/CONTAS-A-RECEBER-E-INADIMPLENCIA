from __future__ import annotations

import csv
import json
import os
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
OUT = RUNTIME / "schema_inventory"
RUNTIME.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)


def load_environment() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        raise RuntimeError(f"Arquivo .env nao encontrado em: {env_path}")
    values = dotenv_values(env_path, encoding="utf-8-sig")
    for key, value in values.items():
        if value is not None:
            os.environ[key] = value
    required = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError("Variaveis ausentes no .env: " + ", ".join(missing))


def conninfo() -> str:
    return psycopg.conninfo.make_conninfo(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        sslmode=os.getenv("DB_SSLMODE", "prefer"),
        connect_timeout=int(os.getenv("DB_CONNECT_TIMEOUT", "15")),
        application_name="sienge_schema_inventory_readonly",
    )


def write_json(name: str, data: Any) -> None:
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def write_csv(name: str, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path = OUT / name
    if not rows:
        path.write_text("", encoding="utf-8-sig")
        return
    fields = fieldnames or list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore", delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


TABLE_TERMS = {
    "financeiro": 30,
    "receber": 35,
    "receb": 22,
    "titulo": 25,
    "parcela": 30,
    "prestacao": 25,
    "baix": 15,
    "cobranca": 20,
    "inadimpl": 25,
    "contrato": 15,
    "venda": 12,
    "cliente": 12,
    "pessoa": 8,
    "obra": 8,
    "empreend": 8,
    "unidade": 8,
}

COLUMN_TERMS = {
    "venc": 20,
    "parcela": 15,
    "valor": 8,
    "saldo": 15,
    "receb": 12,
    "pag": 8,
    "cliente": 10,
    "pessoa": 8,
    "contrato": 10,
    "obra": 8,
    "empreend": 8,
    "unidade": 8,
    "cpf": 5,
    "cnpj": 5,
    "documento": 4,
    "situacao": 5,
    "status": 4,
}


def score_candidate(schema: str, table: str, columns: list[str], kind: str) -> tuple[int, list[str]]:
    name_norm = normalize(table)
    reasons: list[str] = []
    score = 0
    for term, weight in TABLE_TERMS.items():
        if normalize(term) in name_norm:
            score += weight
            reasons.append(f"tabela:{term}")
    col_norms = [normalize(c) for c in columns]
    for term, weight in COLUMN_TERMS.items():
        hits = sum(1 for col in col_norms if normalize(term) in col)
        if hits:
            score += min(weight * hits, weight * 3)
            reasons.append(f"coluna:{term}({hits})")
    if kind == "VIEW":
        score += 3
    if schema.lower() in {"public", "sienge", "financeiro", "receber"}:
        score += 2
    return score, reasons


def fetch_all(cur: psycopg.Cursor, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur.execute(query, params)
    return [dict(row) for row in cur.fetchall()]


def main() -> int:
    try:
        load_environment()
        print("1/5 Conectando ao PostgreSQL em modo somente leitura...")
        with psycopg.connect(conninfo(), row_factory=dict_row, autocommit=False) as conn:
            with conn.cursor() as cur:
                cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
                cur.execute("SET statement_timeout = '180s'")
                cur.execute("SET lock_timeout = '10s'")

                identity = fetch_all(cur, """
                    SELECT current_database() AS database,
                           current_user AS db_user,
                           version() AS version,
                           now() AS server_time,
                           inet_server_addr()::text AS server_address,
                           inet_server_port() AS server_port
                """)[0]
                write_json("00_database_identity.json", identity)
                print(f"Banco: {identity['database']} | usuario: {identity['db_user']}")

                print("2/5 Coletando schemas, tabelas e views...")
                schemas = fetch_all(cur, """
                    SELECT schema_name
                    FROM information_schema.schemata
                    WHERE schema_name NOT IN ('pg_catalog', 'information_schema')
                    ORDER BY schema_name
                """)
                tables = fetch_all(cur, """
                    SELECT t.table_schema,
                           t.table_name,
                           t.table_type,
                           COALESCE(c.reltuples::bigint, 0) AS estimated_rows,
                           pg_total_relation_size(c.oid) AS total_bytes
                    FROM information_schema.tables t
                    LEFT JOIN pg_namespace n ON n.nspname = t.table_schema
                    LEFT JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = t.table_name
                    WHERE t.table_schema NOT IN ('pg_catalog', 'information_schema')
                    ORDER BY t.table_schema, t.table_name
                """)
                write_csv("01_schemas.csv", schemas)
                write_csv("02_tables_views.csv", tables)

                print("3/5 Coletando colunas e chaves estrangeiras...")
                columns = fetch_all(cur, """
                    SELECT table_schema,
                           table_name,
                           ordinal_position,
                           column_name,
                           data_type,
                           udt_name,
                           is_nullable,
                           character_maximum_length,
                           numeric_precision,
                           numeric_scale,
                           column_default
                    FROM information_schema.columns
                    WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                    ORDER BY table_schema, table_name, ordinal_position
                """)
                foreign_keys = fetch_all(cur, """
                    SELECT ns_from.nspname AS from_schema,
                           cl_from.relname AS from_table,
                           att_from.attname AS from_column,
                           ns_to.nspname AS to_schema,
                           cl_to.relname AS to_table,
                           att_to.attname AS to_column,
                           con.conname AS constraint_name
                    FROM pg_constraint con
                    JOIN pg_class cl_from ON cl_from.oid = con.conrelid
                    JOIN pg_namespace ns_from ON ns_from.oid = cl_from.relnamespace
                    JOIN pg_class cl_to ON cl_to.oid = con.confrelid
                    JOIN pg_namespace ns_to ON ns_to.oid = cl_to.relnamespace
                    JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS fk(attnum, ord) ON TRUE
                    JOIN LATERAL unnest(con.confkey) WITH ORDINALITY AS pk(attnum, ord) ON pk.ord = fk.ord
                    JOIN pg_attribute att_from ON att_from.attrelid = con.conrelid AND att_from.attnum = fk.attnum
                    JOIN pg_attribute att_to ON att_to.attrelid = con.confrelid AND att_to.attnum = pk.attnum
                    WHERE con.contype = 'f'
                      AND ns_from.nspname NOT IN ('pg_catalog', 'information_schema')
                    ORDER BY ns_from.nspname, cl_from.relname, con.conname, fk.ord
                """)
                write_csv("03_columns.csv", columns)
                write_csv("04_foreign_keys.csv", foreign_keys)

                print("4/5 Classificando fontes candidatas sem ler dados...")
                cols_by_table: dict[tuple[str, str], list[str]] = defaultdict(list)
                for row in columns:
                    cols_by_table[(row["table_schema"], row["table_name"])].append(row["column_name"])

                candidates: list[dict[str, Any]] = []
                for row in tables:
                    key = (row["table_schema"], row["table_name"])
                    cols = cols_by_table.get(key, [])
                    kind = "VIEW" if "VIEW" in str(row["table_type"]).upper() else "TABLE"
                    score, reasons = score_candidate(row["table_schema"], row["table_name"], cols, kind)
                    if score > 0:
                        candidates.append({
                            "score": score,
                            "schema": row["table_schema"],
                            "table": row["table_name"],
                            "kind": kind,
                            "estimated_rows": row.get("estimated_rows"),
                            "column_count": len(cols),
                            "reasons": ", ".join(reasons),
                            "columns": ", ".join(cols),
                        })
                candidates.sort(key=lambda x: (-x["score"], x["schema"], x["table"]))
                write_csv("05_candidate_tables.csv", candidates)

                top_candidates = candidates[:60]
                top_keys = {(c["schema"], c["table"]) for c in top_candidates}
                top_fks = [
                    fk for fk in foreign_keys
                    if (fk["from_schema"], fk["from_table"]) in top_keys
                    or (fk["to_schema"], fk["to_table"]) in top_keys
                ]
                write_csv("06_candidate_relationships.csv", top_fks)

                lines = [
                    "INVENTARIO DO ESQUEMA DO BACKUP SIENGE",
                    "======================================",
                    f"Banco: {identity['database']}",
                    f"Usuario: {identity['db_user']}",
                    f"Schemas visiveis: {len(schemas)}",
                    f"Tabelas/views visiveis: {len(tables)}",
                    f"Colunas visiveis: {len(columns)}",
                    f"Chaves estrangeiras: {len(foreign_keys)}",
                    f"Candidatas por nome/coluna: {len(candidates)}",
                    "",
                    "TOP 60 CANDIDATAS",
                    "-----------------",
                ]
                for index, item in enumerate(top_candidates, start=1):
                    lines.append(
                        f"{index:02d}. score={item['score']:03d} "
                        f"{item['schema']}.{item['table']} [{item['kind']}] "
                        f"linhas_est={item['estimated_rows']} colunas={item['column_count']}"
                    )
                    lines.append(f"    motivos: {item['reasons']}")
                    lines.append(f"    campos: {item['columns']}")
                (OUT / "07_candidate_summary.txt").write_text("\n".join(lines), encoding="utf-8")

                manifest = {
                    "containsCustomerRows": False,
                    "containsFinancialValues": False,
                    "containsPasswords": False,
                    "files": sorted(p.name for p in OUT.iterdir() if p.is_file()),
                    "counts": {
                        "schemas": len(schemas),
                        "tablesViews": len(tables),
                        "columns": len(columns),
                        "foreignKeys": len(foreign_keys),
                        "candidates": len(candidates),
                    },
                }
                write_json("99_manifest.json", manifest)
                conn.rollback()

        print("5/5 Criando ZIP compartilhavel...")
        zip_path = RUNTIME / "inventario_esquema_compartilhavel.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(OUT.iterdir()):
                if file.is_file():
                    archive.write(file, arcname=file.name)
        print(f"Inventario concluido: {zip_path}")
        print("O ZIP contem somente metadados do esquema; nao contem clientes, valores ou senha.")
        return 0
    except Exception as exc:
        error_path = RUNTIME / "inventory_error.txt"
        error_path.write_text(str(exc), encoding="utf-8")
        print(f"ERRO: {exc}", file=sys.stderr)
        print(f"Detalhe salvo em: {error_path}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
