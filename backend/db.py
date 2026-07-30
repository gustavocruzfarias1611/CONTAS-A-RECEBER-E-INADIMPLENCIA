from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

APP_ROOT = Path(__file__).resolve().parents[1]


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def normalize_identifier(value: str | None) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]", "", text.lower())


def qname(schema: str, table: str) -> str:
    return f'"{schema.replace(chr(34), chr(34)*2)}"."{table.replace(chr(34), chr(34)*2)}"'


FIELD_ALIASES: dict[str, list[str]] = {
    "source_id": ["idparcela", "parcelaid", "id_parcela", "idrecebivel", "idtitulo", "id_titulo", "codigo_parcela", "codparcela"],
    "client_id": ["idcliente", "clienteid", "id_cliente", "codigocliente", "codigo_cliente", "codcliente", "pessoaid", "idpessoa"],
    "client": ["nomecliente", "nome_cliente", "cliente", "razaosocial", "razao_social", "nomepessoa", "nome_pessoa"],
    "cpf_cnpj": ["cpfcnpj", "cpf_cnpj", "cnpjcpf", "documento", "cpf", "cnpj", "numero_documento"],
    "phone": ["telefone", "fone", "celular", "telefonecliente", "telefone_cliente"],
    "email": ["email", "e_mail", "emailcliente", "email_cliente"],
    "work": ["obra", "nomeobra", "nome_obra", "centrocusto", "centro_custo", "descricaoobra", "descricao_obra"],
    "enterprise": ["empreendimento", "nomeempreendimento", "nome_empreendimento", "projeto", "incorporacao"],
    "block": ["bloco", "torre", "quadra"],
    "unit": ["unidade", "numerounidade", "numero_unidade", "unidadeimobiliaria", "unidade_imobiliaria", "apartamento", "lote"],
    "contract": ["contrato", "numerocontrato", "numero_contrato", "codigocontrato", "codigo_contrato", "titulo", "numerotitulo", "numero_titulo"],
    "sale_date": ["datavenda", "data_venda", "datacontrato", "data_contrato", "dataemissao_contrato"],
    "installment": ["parcela", "numeroparcela", "numero_parcela", "numparcela", "sequencia", "sequenciaparcela"],
    "installment_type": ["tipoparcela", "tipo_parcela", "tipocondicao", "tipo_condicao", "condicaopagamento", "condicao_pagamento"],
    "issue_date": ["dataemissao", "data_emissao", "emissao", "datainclusao", "data_inclusao"],
    "due_date": ["datavencimento", "data_vencimento", "vencimento", "dtvencimento", "dt_vencimento"],
    "original_value": ["valororiginal", "valor_original", "valorparcela", "valor_parcela", "valortitulo", "valor_titulo", "valorprevisto", "valor_previsto"],
    "interest": ["juros", "valorjuros", "valor_juros", "juroscalculado", "juros_calculado"],
    "fine": ["multa", "valormulta", "valor_multa"],
    "correction": ["correcaomonetaria", "correcao_monetaria", "correcao", "valorcorrecao", "valor_correcao"],
    "updated_value": ["valoratualizado", "valor_atualizado", "valorcorrigido", "valor_corrigido", "valorcalculado", "valor_calculado"],
    "received_value": ["valorrecebido", "valor_recebido", "valorpago", "valor_pago", "valorbaixado", "valor_baixado", "totalrecebido"],
    "balance": ["saldo", "saldoaberto", "saldo_aberto", "saldoareceber", "saldo_a_receber", "saldopendente", "saldo_pendente", "valoraberto", "valor_aberto"],
    "financial_status": ["situacao", "statusparcela", "status_parcela", "situacaoparcela", "situacao_parcela", "situacaotitulo"],
    "collection_status": ["statuscobranca", "status_cobranca", "situacaocobranca", "situacao_cobranca", "etapacobranca", "etapa_cobranca"],
    "owner": ["responsavelcobranca", "responsavel_cobranca", "responsavel", "usuarioresponsavel", "usuario_responsavel"],
    "last_action": ["ultimocontato", "ultimo_contato", "ultimaacao", "ultima_acao", "dataultimocontato", "data_ultimo_contato"],
    "next_action": ["proximaacao", "proxima_acao", "dataproximaacao", "data_proxima_acao", "promessapagamento", "promessa_pagamento"],
    "notes": ["observacoes", "observacao", "historico", "comentario", "comentarios"],
}

REQUIRED_WEIGHTS = {
    "due_date": 28,
    "original_value": 22,
    "client": 20,
    "balance": 14,
    "received_value": 10,
    "contract": 8,
    "installment": 6,
    "client_id": 5,
    "work": 5,
    "unit": 4,
    "cpf_cnpj": 3,
}


@dataclass(frozen=True)
class TableRef:
    schema: str
    table: str
    kind: str
    columns: tuple[str, ...]

    @property
    def key(self) -> tuple[str, str]:
        return (self.schema, self.table)


@dataclass(frozen=True)
class ForeignKey:
    from_schema: str
    from_table: str
    from_column: str
    to_schema: str
    to_table: str
    to_column: str


class DatabaseError(RuntimeError):
    pass


class SiengeDatabase:
    def __init__(self) -> None:
        self.connect_timeout = _env_int("DB_CONNECT_TIMEOUT", 10)
        self.statement_timeout_ms = _env_int("DB_STATEMENT_TIMEOUT_MS", 120000)
        self.max_rows = _env_int("DB_MAX_ROWS", 200000)
        self.schemas = [s.strip() for s in os.getenv("DB_SCHEMAS", "").split(",") if s.strip()]
        self.source_sql_file = Path(os.getenv("SOURCE_SQL_FILE", "config/source.sql"))
        if not self.source_sql_file.is_absolute():
            self.source_sql_file = APP_ROOT / self.source_sql_file
        self._cache: dict[str, tuple[float, Any]] = {}
        self.cache_ttl = _env_int("CACHE_TTL_SECONDS", 300)
        self.min_discovery_confidence = _env_int("DB_MIN_DISCOVERY_CONFIDENCE", 70)

    def conninfo(self) -> str:
        required = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"]
        missing = [name for name in required if not os.getenv(name)]
        if missing:
            raise DatabaseError(f"Variáveis ausentes no .env: {', '.join(missing)}")
        return psycopg.conninfo.make_conninfo(
            host=os.environ["DB_HOST"],
            port=os.environ["DB_PORT"],
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            sslmode=os.getenv("DB_SSLMODE", "prefer"),
            connect_timeout=self.connect_timeout,
            application_name="dashboard_sienge_readonly",
        )

    def connect(self) -> psycopg.Connection:
        try:
            conn = psycopg.connect(self.conninfo(), row_factory=dict_row, autocommit=False)
            with conn.cursor() as cur:
                cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
                cur.execute("SELECT set_config('statement_timeout', %s, false)", (str(self.statement_timeout_ms),))
                cur.execute("SELECT set_config('lock_timeout', '10000', false)")
                cur.execute("SELECT set_config('idle_in_transaction_session_timeout', '60000', false)")
            conn.commit()
            return conn
        except Exception as exc:  # psycopg raises several subclasses depending on failure stage
            raise DatabaseError(self._friendly_connection_error(exc)) from exc

    @staticmethod
    def _friendly_connection_error(exc: Exception) -> str:
        text = str(exc).strip()
        low = text.lower()
        if "connection refused" in low:
            return "Conexão recusada pelo servidor PostgreSQL. Verifique porta, serviço, firewall, VPN e pg_hba.conf."
        if "timeout" in low or "timed out" in low:
            return "Tempo esgotado ao conectar. Verifique rota de rede, VPN, firewall e liberação do IP."
        if "password authentication failed" in low:
            return "Falha de autenticação. Revise usuário e senha do banco."
        if "no pg_hba.conf entry" in low:
            return "O PostgreSQL recusou o IP de origem no pg_hba.conf. Solicite liberação da máquina do dashboard."
        return f"Falha de conexão com o PostgreSQL: {text}"

    def health(self) -> dict[str, Any]:
        started = time.perf_counter()
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT current_database() AS database, current_user AS db_user, "
                "version() AS version, now() AS server_time, inet_server_addr()::text AS server_address"
            )
            row = cur.fetchone()
            conn.rollback()
        return {
            "ok": True,
            "latencyMs": round((time.perf_counter() - started) * 1000, 1),
            **self._jsonable(row),
        }

    def _schema_filter_sql(self, alias: str = "c") -> tuple[str, list[Any]]:
        if self.schemas:
            return f"AND {alias}.table_schema = ANY(%s)", [self.schemas]
        return f"AND {alias}.table_schema NOT IN ('pg_catalog','information_schema')", []

    def introspect_tables(self, conn: psycopg.Connection) -> list[TableRef]:
        extra, params = self._schema_filter_sql("c")
        query = f"""
            SELECT c.table_schema, c.table_name,
                   COALESCE(t.table_type, 'UNKNOWN') AS table_type,
                   array_agg(c.column_name ORDER BY c.ordinal_position) AS columns
            FROM information_schema.columns c
            LEFT JOIN information_schema.tables t
              ON t.table_schema = c.table_schema AND t.table_name = c.table_name
            WHERE 1=1 {extra}
            GROUP BY c.table_schema, c.table_name, t.table_type
            ORDER BY c.table_schema, c.table_name
        """
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
        return [TableRef(r["table_schema"], r["table_name"], r["table_type"], tuple(r["columns"])) for r in rows]

    def introspect_foreign_keys(self, conn: psycopg.Connection) -> list[ForeignKey]:
        schema_clause = ""
        params: list[Any] = []
        if self.schemas:
            schema_clause = "AND ns_from.nspname = ANY(%s)"
            params.append(self.schemas)
        query = f"""
            SELECT ns_from.nspname AS from_schema, cl_from.relname AS from_table,
                   att_from.attname AS from_column,
                   ns_to.nspname AS to_schema, cl_to.relname AS to_table,
                   att_to.attname AS to_column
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
              AND ns_from.nspname NOT IN ('pg_catalog','information_schema')
              {schema_clause}
        """
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
        return [ForeignKey(**r) for r in rows]

    @staticmethod
    def _best_column(columns: Iterable[str], aliases: Iterable[str]) -> tuple[str | None, int]:
        normalized = [(col, normalize_identifier(col)) for col in columns]
        alias_norm = [normalize_identifier(a) for a in aliases]
        best: tuple[str | None, int] = (None, 0)
        for col, norm in normalized:
            for alias in alias_norm:
                if not alias:
                    continue
                score = 0
                if norm == alias:
                    score = 100
                elif norm.startswith(alias) or norm.endswith(alias):
                    score = 70 - min(20, abs(len(norm) - len(alias)))
                elif alias in norm:
                    score = 45 - min(15, abs(len(norm) - len(alias)))
                if score > best[1]:
                    best = (col, score)
        return best

    def map_fields(self, table: TableRef) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for field, aliases in FIELD_ALIASES.items():
            column, score = self._best_column(table.columns, aliases)
            if column and score >= 35:
                mapping[field] = column
        return mapping

    def table_score(self, table: TableRef, mapping: dict[str, str]) -> int:
        score = sum(weight for field, weight in REQUIRED_WEIGHTS.items() if field in mapping)
        name = normalize_identifier(table.table)
        if any(k in name for k in ("receber", "recebiv", "parcela", "titulo", "financeir", "inadimpl")):
            score += 18
        if table.kind == "VIEW":
            score += 5
        if "due_date" not in mapping or not ({"original_value", "updated_value", "balance"} & mapping.keys()):
            score -= 60
        return score

    def _outbound_join_plan(
        self,
        source: TableRef,
        tables_by_key: dict[tuple[str, str], TableRef],
        fks: list[ForeignKey],
        source_mapping: dict[str, str],
    ) -> tuple[list[dict[str, Any]], dict[str, tuple[int, str]]]:
        selected_fields: dict[str, tuple[int, str]] = {field: (0, col) for field, col in source_mapping.items()}
        joins: list[dict[str, Any]] = []
        joined_keys = {source.key}
        frontier: list[tuple[TableRef, int]] = [(source, 0)]
        max_joins = 4

        while frontier and len(joins) < max_joins:
            current, current_alias = frontier.pop(0)
            candidates = [fk for fk in fks if (fk.from_schema, fk.from_table) == current.key]
            scored: list[tuple[int, ForeignKey, TableRef, dict[str, str]]] = []
            for fk in candidates:
                target = tables_by_key.get((fk.to_schema, fk.to_table))
                if not target or target.key in joined_keys:
                    continue
                mapping = self.map_fields(target)
                gains = [f for f in mapping if f not in selected_fields]
                gain_score = sum(REQUIRED_WEIGHTS.get(f, 1) for f in gains)
                if gain_score > 0:
                    scored.append((gain_score, fk, target, mapping))
            scored.sort(key=lambda item: item[0], reverse=True)
            for _, fk, target, mapping in scored:
                if len(joins) >= max_joins:
                    break
                alias_idx = len(joins) + 1
                joins.append({
                    "alias": alias_idx,
                    "fromAlias": current_alias,
                    "fromColumn": fk.from_column,
                    "schema": target.schema,
                    "table": target.table,
                    "toColumn": fk.to_column,
                })
                joined_keys.add(target.key)
                frontier.append((target, alias_idx))
                for field, column in mapping.items():
                    if field not in selected_fields:
                        selected_fields[field] = (alias_idx, column)
        return joins, selected_fields


    def _candidate_data_score(self, conn: psycopg.Connection, table: TableRef, mapping: dict[str, str]) -> int:
        sample_fields = [
            field for field in (
                "due_date", "original_value", "updated_value", "balance",
                "client", "client_id", "contract", "work"
            ) if field in mapping
        ]
        if "due_date" not in sample_fields or not any(
            field in sample_fields for field in ("original_value", "updated_value", "balance")
        ):
            return -30
        select_items = [
            sql.SQL("{} AS {}").format(sql.Identifier(mapping[field]), sql.Identifier(field))
            for field in sample_fields
        ]
        query = sql.SQL("SELECT {} FROM {}.{} WHERE {} IS NOT NULL LIMIT 100").format(
            sql.SQL(", ").join(select_items),
            sql.Identifier(table.schema),
            sql.Identifier(table.table),
            sql.Identifier(mapping["due_date"]),
        )
        try:
            with conn.cursor() as cur:
                cur.execute(query)
                rows = cur.fetchall()
        except Exception:
            conn.rollback()
            return -25
        if not rows:
            return -20
        total = len(rows)
        due_ok = sum(1 for row in rows if self._date_iso(row.get("due_date")))
        amount_ok = 0
        client_ok = 0
        clients: set[str] = set()
        works: set[str] = set()
        for row in rows:
            amount = 0.0
            for field in ("balance", "updated_value", "original_value"):
                if field in row and row.get(field) not in (None, ""):
                    amount = self._decimal(row.get(field))
                    if amount:
                        break
            if amount != 0:
                amount_ok += 1
            client = self._text(row.get("client")) or self._text(row.get("client_id"))
            if client:
                client_ok += 1
                clients.add(client)
            work = self._text(row.get("work"))
            if work:
                works.add(work)
        score = 0
        score += round(25 * due_ok / total)
        score += round(25 * amount_ok / total)
        score += round(15 * client_ok / total)
        if len(clients) > 1:
            score += 5
        if len(works) > 1:
            score += 5
        return score

    def discover(self, conn: psycopg.Connection) -> dict[str, Any]:
        tables = self.introspect_tables(conn)
        fks = self.introspect_foreign_keys(conn)
        candidates = []
        for table in tables:
            mapping = self.map_fields(table)
            structural_score = self.table_score(table, mapping)
            candidates.append({
                "tableRef": table,
                "mapping": mapping,
                "structuralScore": structural_score,
                "dataScore": 0,
                "score": structural_score,
            })
        candidates.sort(key=lambda x: x["structuralScore"], reverse=True)
        for candidate in candidates[:20]:
            candidate["dataScore"] = self._candidate_data_score(
                conn, candidate["tableRef"], candidate["mapping"]
            )
            candidate["score"] = candidate["structuralScore"] + candidate["dataScore"]
        candidates.sort(key=lambda x: x["score"], reverse=True)
        if not candidates or candidates[0]["score"] < 35:
            raise DatabaseError("Nenhuma tabela ou view financeira compatível foi localizada automaticamente.")
        source_info = candidates[0]
        source: TableRef = source_info["tableRef"]
        tables_by_key = {t.key: t for t in tables}
        joins, selected_fields = self._outbound_join_plan(source, tables_by_key, fks, source_info["mapping"])
        confidence = min(100, max(0, source_info["score"]))
        critical = {"client", "due_date"}
        amount_ok = any(f in selected_fields for f in ("original_value", "updated_value", "balance"))
        if not critical.issubset(selected_fields) or not amount_ok:
            confidence = min(confidence, 45)
        return {
            "source": {"schema": source.schema, "table": source.table, "kind": source.kind},
            "score": source_info["score"],
            "confidence": confidence,
            "fields": {field: {"tableAlias": alias, "column": column} for field, (alias, column) in selected_fields.items()},
            "joins": joins,
            "candidates": [
                {
                    "schema": c["tableRef"].schema,
                    "table": c["tableRef"].table,
                    "kind": c["tableRef"].kind,
                    "score": c["score"],
                    "structuralScore": c.get("structuralScore", c["score"]),
                    "dataScore": c.get("dataScore", 0),
                    "mappedFields": sorted(c["mapping"].keys()),
                    "columns": list(c["tableRef"].columns),
                }
                for c in candidates[:25]
            ],
            "tableCount": len(tables),
            "foreignKeyCount": len(fks),
        }

    def _select_from_discovery(self, discovery: dict[str, Any]) -> sql.Composed:
        source = discovery["source"]
        fields = discovery["fields"]
        select_items: list[sql.Composable] = []
        for field in FIELD_ALIASES:
            item = fields.get(field)
            if item:
                select_items.append(
                    sql.SQL("{}.{} AS {}").format(
                        sql.Identifier(f"t{item['tableAlias']}"),
                        sql.Identifier(item["column"]),
                        sql.Identifier(field),
                    )
                )
            else:
                select_items.append(sql.SQL("NULL AS {}").format(sql.Identifier(field)))
        query = sql.SQL("SELECT {} FROM {}.{} AS t0").format(
            sql.SQL(", ").join(select_items),
            sql.Identifier(source["schema"]),
            sql.Identifier(source["table"]),
        )
        for join in discovery["joins"]:
            query += sql.SQL(" LEFT JOIN {}.{} AS {} ON {}.{} = {}.{}").format(
                sql.Identifier(join["schema"]),
                sql.Identifier(join["table"]),
                sql.Identifier(f"t{join['alias']}"),
                sql.Identifier(f"t{join['fromAlias']}"),
                sql.Identifier(join["fromColumn"]),
                sql.Identifier(f"t{join['alias']}"),
                sql.Identifier(join["toColumn"]),
            )
        query += sql.SQL(" LIMIT %s")
        return query

    def _load_custom_sql(self) -> str | None:
        if not self.source_sql_file.exists():
            return None
        text = self.source_sql_file.read_text(encoding="utf-8").strip()
        if not text or text.startswith("--") and "SELECT" not in text.upper():
            return None
        if ";" in text.rstrip(";"):
            raise DatabaseError("O arquivo source.sql deve conter apenas uma consulta SELECT.")
        if not re.match(r"^\s*(WITH\b|SELECT\b)", text, flags=re.I):
            raise DatabaseError("O arquivo source.sql deve iniciar com SELECT ou WITH.")
        return text.rstrip(";")

    def fetch_raw_records(self, conn: psycopg.Connection, discovery: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
        custom = self._load_custom_sql()
        try:
            with conn.cursor() as cur:
                if custom:
                    cur.execute(f"SELECT * FROM ({custom}) AS source_data LIMIT %s", (self.max_rows,))
                    source_name = str(self.source_sql_file.relative_to(APP_ROOT)) if self.source_sql_file.is_relative_to(APP_ROOT) else str(self.source_sql_file)
                else:
                    cur.execute(self._select_from_discovery(discovery), (self.max_rows,))
                    source_name = f"{discovery['source']['schema']}.{discovery['source']['table']}"
                rows = cur.fetchall()
        except Exception as exc:
            text = str(exc).lower()
            conn.rollback()
            if "statement timeout" in text or "canceling statement" in text:
                raise DatabaseError(
                    "A consulta real excedeu o tempo limite do PostgreSQL. "
                    "Aplique a consulta otimizada e confirme "
                    "DB_STATEMENT_TIMEOUT_MS=600000 no arquivo .env."
                ) from exc
            raise DatabaseError(f"Falha ao executar config/source.sql: {exc}") from exc
        return [dict(r) for r in rows], source_name

    def _client_catalog_plan(self, tables: list[TableRef]) -> tuple[int, TableRef, dict[str, str]] | None:
        ranked: list[tuple[int, TableRef, dict[str, str]]] = []
        for table in tables:
            mapping = self.map_fields(table)
            score = 0
            if "client" in mapping:
                score += 40
            if "client_id" in mapping:
                score += 20
            if "cpf_cnpj" in mapping:
                score += 20
            if "phone" in mapping or "email" in mapping:
                score += 10
            name = normalize_identifier(table.table)
            if any(k in name for k in ("cliente", "pessoa", "credor")):
                score += 20
            if "due_date" in mapping:
                score -= 15
            ranked.append((score, table, mapping))
        ranked.sort(key=lambda x: x[0], reverse=True)
        if not ranked or ranked[0][0] < 40:
            return None
        return ranked[0]

    def discover_client_catalog(self, conn: psycopg.Connection, tables: list[TableRef] | None = None) -> dict[str, Any]:
        tables = tables or self.introspect_tables(conn)
        plan = self._client_catalog_plan(tables)
        if not plan:
            return {"count": None, "source": None, "warning": "Cadastro geral de clientes não identificado."}
        score, table, mapping = plan
        id_col = mapping.get("client_id") or mapping.get("cpf_cnpj") or mapping["client"]
        query = sql.SQL("SELECT COUNT(DISTINCT {}) AS total FROM {}.{}").format(
            sql.Identifier(id_col), sql.Identifier(table.schema), sql.Identifier(table.table)
        )
        with conn.cursor() as cur:
            cur.execute(query)
            total = cur.fetchone()["total"]
        return {"count": int(total or 0), "source": f"{table.schema}.{table.table}", "score": score}

    def fetch_client_catalog(self, conn: psycopg.Connection, tables: list[TableRef] | None = None) -> tuple[list[dict[str, Any]], str | None]:
        tables = tables or self.introspect_tables(conn)
        plan = self._client_catalog_plan(tables)
        if not plan:
            return [], None
        _, table, mapping = plan
        fields = ("client_id", "client", "cpf_cnpj", "phone", "email")
        select_items: list[sql.Composable] = []
        for field in fields:
            column = mapping.get(field)
            if column:
                select_items.append(sql.SQL("{} AS {}").format(sql.Identifier(column), sql.Identifier(field)))
            else:
                select_items.append(sql.SQL("NULL AS {}").format(sql.Identifier(field)))
        query = sql.SQL("SELECT DISTINCT {} FROM {}.{} LIMIT %s").format(
            sql.SQL(", ").join(select_items), sql.Identifier(table.schema), sql.Identifier(table.table)
        )
        with conn.cursor() as cur:
            cur.execute(query, (self.max_rows,))
            rows = cur.fetchall()
        catalog = []
        seen: set[str] = set()
        for row in rows:
            client = self._text(row.get("client"))
            client_id = self._text(row.get("client_id"))
            doc = self._text(row.get("cpf_cnpj"))
            if not client and not client_id and not doc:
                continue
            key = client_id or doc or normalize_identifier(client)
            if not key or key in seen:
                continue
            seen.add(key)
            catalog.append({
                "clientId": client_id or hashlib.sha1((doc or client).encode()).hexdigest()[:12],
                "client": client or (f"Cliente {client_id}" if client_id else "Cliente não identificado"),
                "cpfCnpj": doc,
                "phone": self._text(row.get("phone")),
                "email": self._text(row.get("email")),
            })
        return catalog, f"{table.schema}.{table.table}"

    @staticmethod
    def _decimal(value: Any) -> float:
        if value is None or value == "":
            return 0.0
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip().replace("R$", "").replace(" ", "")
        if "," in text and "." in text:
            text = text.replace(".", "").replace(",", ".")
        elif "," in text:
            text = text.replace(",", ".")
        try:
            return float(text)
        except ValueError:
            return 0.0

    @staticmethod
    def _date_iso(value: Any) -> str | None:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return datetime.combine(value, datetime.min.time()).isoformat()
        text = str(value).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(text[:19], fmt).isoformat()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
        except ValueError:
            return None

    @staticmethod
    def _text(value: Any, default: str = "") -> str:
        if value is None:
            return default
        return str(value).strip()

    @staticmethod
    def _aging(due: date | None, balance: float, today: date) -> tuple[int, str, str]:
        if balance <= 0:
            return 0, "Liquidada", "Paga"
        if due is None:
            return 0, "Sem vencimento", "Em aberto"
        delta = (today - due).days
        if delta < -15:
            return 0, "A vencer", "A vencer"
        if -15 <= delta < 0:
            return 0, "A vencer em até 15 dias", "A vencer"
        if delta <= 15:
            return delta, "1 a 15 dias", "Vencida"
        if delta <= 30:
            return delta, "16 a 30 dias", "Vencida"
        if delta <= 60:
            return delta, "31 a 60 dias", "Vencida"
        if delta <= 90:
            return delta, "61 a 90 dias", "Vencida"
        if delta <= 180:
            return delta, "91 a 180 dias", "Vencida"
        return delta, "Acima de 180 dias", "Vencida"

    def normalize_rows(self, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
        today = date.today()
        installments: list[dict[str, Any]] = []
        skipped = {"withoutDueDate": 0, "cancelledOrReplaced": 0, "withoutClient": 0, "duplicates": 0}
        seen: set[str] = set()
        cancelled_terms = ("cancel", "substitu", "renegociad", "excluid", "estorn")

        for idx, row in enumerate(rows, start=1):
            client = self._text(row.get("client"))
            client_id = self._text(row.get("client_id"))
            if not client:
                client = f"Cliente {client_id}" if client_id else "Cliente não identificado"
                skipped["withoutClient"] += 1
            status_text = self._text(row.get("financial_status"))
            status_norm = normalize_identifier(status_text)
            original = self._decimal(row.get("original_value"))
            updated = self._decimal(row.get("updated_value"))
            received = self._decimal(row.get("received_value"))
            explicit_balance = self._decimal(row.get("balance"))
            principal = original or updated
            balance = explicit_balance if row.get("balance") not in (None, "") else max(0.0, (updated or original) - received)
            if any(term in status_norm for term in cancelled_terms) and balance <= 0:
                skipped["cancelledOrReplaced"] += 1
                continue
            due_iso = self._date_iso(row.get("due_date"))
            issue_iso = self._date_iso(row.get("issue_date")) or due_iso
            sale_iso = self._date_iso(row.get("sale_date"))
            due_date = datetime.fromisoformat(due_iso).date() if due_iso else None
            if due_date is None:
                skipped["withoutDueDate"] += 1
            days_late, aging, calculated_status = self._aging(due_date, balance, today)
            status = status_text or calculated_status
            if balance <= 0:
                status = "Paga"
            elif days_late > 0 and received > 0:
                status = "Pago parcialmente"
            elif days_late > 0:
                status = "Vencida"
            else:
                status = "A vencer"
            interest = self._decimal(row.get("interest"))
            fine = self._decimal(row.get("fine"))
            correction = self._decimal(row.get("correction"))
            updated_value = updated or (balance + interest + fine + correction)
            contract = self._text(row.get("contract"), "Sem contrato")
            installment_no = self._text(row.get("installment"), str(idx))
            raw_id = self._text(row.get("source_id"))
            fingerprint = raw_id or "|".join([client_id, contract, installment_no, due_iso or "", f"{principal:.4f}"])
            item_id = hashlib.sha1(fingerprint.encode("utf-8", errors="ignore")).hexdigest()[:20]
            if item_id in seen:
                skipped["duplicates"] += 1
                continue
            seen.add(item_id)
            installments.append({
                "id": item_id,
                "clientId": client_id or hashlib.sha1(client.encode()).hexdigest()[:12],
                "client": client,
                "cpfCnpj": self._text(row.get("cpf_cnpj")),
                "phone": self._text(row.get("phone")),
                "email": self._text(row.get("email")),
                "work": self._text(row.get("work"), "Não informado"),
                "enterprise": self._text(row.get("enterprise")) or self._text(row.get("work"), "Não informado"),
                "block": self._text(row.get("block"), "—"),
                "unit": self._text(row.get("unit"), "—"),
                "contract": contract,
                "saleDate": sale_iso,
                "installment": installment_no,
                "type": self._text(row.get("installment_type"), "Não informado"),
                "issueDate": issue_iso,
                "dueDate": due_iso,
                "originalValue": round(principal, 2),
                "interest": round(interest, 2),
                "fine": round(fine, 2),
                "correction": round(correction, 2),
                "updatedValue": round(updated_value, 2),
                "receivedValue": round(received, 2),
                "balance": round(max(0.0, balance), 2),
                "daysLate": max(0, days_late),
                "aging": aging,
                "status": status,
                "collectionStatus": self._text(row.get("collection_status"), "Não informado"),
                "owner": self._text(row.get("owner"), "Não informado"),
                "lastAction": self._date_iso(row.get("last_action")) or "—",
                "nextAction": self._date_iso(row.get("next_action")) or "—",
                "notes": self._text(row.get("notes")),
            })
        return installments, skipped

    @staticmethod
    def _jsonable(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: SiengeDatabase._jsonable(v) for k, v in value.items()}
        if isinstance(value, list):
            return [SiengeDatabase._jsonable(v) for v in value]
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return float(value)
        return value


    def _custom_discovery_report(self) -> dict[str, Any]:
        """Metadados fixos quando config/source.sql foi validado para este backup."""
        return {
            "source": {"schema": "config", "table": self.source_sql_file.name, "kind": "CUSTOM SQL"},
            "score": 100,
            "confidence": 100,
            "fields": {
                field: {"tableAlias": "source_data", "column": field}
                for field in FIELD_ALIASES
            },
            "joins": [],
            "candidates": [],
            "tableCount": None,
            "foreignKeyCount": None,
        }

    def _fetch_sienge_client_catalog(
        self, conn: psycopg.Connection
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """
        Lê o cadastro real de clientes do esquema identificado no inventário.
        A consulta não depende da descoberta genérica e não inventa contatos.
        """
        query = """
            WITH telefone_principal AS (
                SELECT DISTINCT ON (f.cdcliente)
                    f.cdcliente,
                    f.nufone
                FROM public.ecadfonecliente AS f
                ORDER BY
                    f.cdcliente,
                    CASE
                        WHEN UPPER(COALESCE(f.flprincipal, '')) IN ('S', 'Y', '1', 'T')
                        THEN 0 ELSE 1
                    END,
                    f.cdfonecliente
            )
            SELECT
                c.cdcliente::text AS client_id,
                c.nmcliente::text AS client,
                COALESCE(NULLIF(cf.nucpf, ''), NULLIF(cj.nucnpj, ''))::text AS cpf_cnpj,
                COALESCE(NULLIF(c.nufonecel, ''), NULLIF(tp.nufone, ''))::text AS phone,
                NULLIF(c.deemail, '')::text AS email
            FROM public.ecadcliente AS c
            LEFT JOIN public.ecadclifis AS cf
                ON cf.cdcliente = c.cdcliente
            LEFT JOIN public.ecadclijur AS cj
                ON cj.cdcliente = c.cdcliente
            LEFT JOIN telefone_principal AS tp
                ON tp.cdcliente = c.cdcliente
            ORDER BY c.cdcliente
            LIMIT %s
        """
        try:
            with conn.cursor() as cur:
                cur.execute(query, (self.max_rows,))
                rows = [dict(row) for row in cur.fetchall()]
        except Exception as exc:
            conn.rollback()
            raise DatabaseError(
                "A consulta financeira foi localizada, mas o cadastro real de clientes "
                f"não pôde ser lido: {exc}"
            ) from exc

        catalog: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in rows:
            client = self._text(row.get("client"))
            client_id = self._text(row.get("client_id"))
            doc = self._text(row.get("cpf_cnpj"))
            if not client and not client_id and not doc:
                continue
            key = client_id or doc or normalize_identifier(client)
            if not key or key in seen:
                continue
            seen.add(key)
            catalog.append({
                "clientId": client_id or hashlib.sha1((doc or client).encode()).hexdigest()[:12],
                "client": client or (f"Cliente {client_id}" if client_id else "Cliente não identificado"),
                "cpfCnpj": doc,
                "phone": self._text(row.get("phone")),
                "email": self._text(row.get("email")),
            })

        meta = {
            "count": len(catalog),
            "source": "public.ecadcliente + public.ecadclifis/ecadclijur",
            "score": 100,
        }
        return catalog, meta

    def dashboard_data(self, force: bool = False) -> dict[str, Any]:
        cache_key = "dashboard"
        if not force and cache_key in self._cache:
            cached_at, data = self._cache[cache_key]
            if time.time() - cached_at < self.cache_ttl:
                return {
                    **data,
                    "cache": {
                        "hit": True,
                        "ageSeconds": int(time.time() - cached_at),
                    },
                }

        started = time.perf_counter()
        custom_sql = self._load_custom_sql()

        with self.connect() as conn:
            if custom_sql:
                # O SQL foi construído a partir do inventário deste backup.
                # Não execute a descoberta genérica antes dele.
                discovery = self._custom_discovery_report()
            else:
                discovery = self.discover(conn)
                if discovery["confidence"] < self.min_discovery_confidence:
                    source = discovery["source"]
                    raise DatabaseError(
                        "Mapeamento automático não confiável para o backup atual "
                        f"({discovery['confidence']}%). Fonte sugerida: "
                        f"{source['schema']}.{source['table']}. "
                        "O dashboard foi bloqueado para não exibir clientes, obras "
                        "ou valores incorretos. Configure config/source.sql."
                    )

            rows, source_name = self.fetch_raw_records(conn, discovery)

            if custom_sql:
                client_catalog_rows, client_catalog_meta = self._fetch_sienge_client_catalog(conn)
                client_catalog_source = client_catalog_meta["source"]
            else:
                tables = self.introspect_tables(conn)
                client_catalog_meta = self.discover_client_catalog(conn, tables)
                client_catalog_rows, client_catalog_source = self.fetch_client_catalog(conn, tables)

            conn.rollback()

        installments, skipped = self.normalize_rows(rows)
        data = {
            "ok": True,
            "generatedAt": datetime.now().isoformat(),
            "source": source_name,
            "recordsRead": len(rows),
            "recordsReturned": len(installments),
            "truncated": len(rows) >= self.max_rows,
            "registeredClientCount": client_catalog_meta.get("count"),
            "clientCatalogSource": client_catalog_source or client_catalog_meta.get("source"),
            "clientCatalog": client_catalog_rows,
            "installments": installments,
            "skipped": skipped,
            "discovery": {
                "source": discovery["source"],
                "confidence": discovery["confidence"],
                "score": discovery["score"],
                "mappedFields": sorted(discovery["fields"].keys()),
                "joins": discovery["joins"],
                "tableCount": discovery["tableCount"],
                "foreignKeyCount": discovery["foreignKeyCount"],
            },
            "elapsedMs": round((time.perf_counter() - started) * 1000, 1),
            "cache": {"hit": False, "ageSeconds": 0},
        }
        self._cache[cache_key] = (time.time(), data)
        return data

    def schema_report(self) -> dict[str, Any]:
        custom_sql = self._load_custom_sql()
        with self.connect() as conn:
            if custom_sql:
                discovery = self._custom_discovery_report()
                _, catalog = self._fetch_sienge_client_catalog(conn)
            else:
                discovery = self.discover(conn)
                catalog = self.discover_client_catalog(conn)
            conn.rollback()

        return {
            "ok": True,
            "generatedAt": datetime.now().isoformat(),
            "selectedSource": discovery["source"],
            "confidence": discovery["confidence"],
            "score": discovery["score"],
            "mappedFields": discovery["fields"],
            "joins": discovery["joins"],
            "candidates": discovery["candidates"],
            "tableCount": discovery["tableCount"],
            "foreignKeyCount": discovery["foreignKeyCount"],
            "clientCatalog": catalog,
            "customSqlEnabled": bool(custom_sql),
        }

    def clear_cache(self) -> None:
        self._cache.clear()
