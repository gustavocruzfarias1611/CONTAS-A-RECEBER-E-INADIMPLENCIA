from __future__ import annotations

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", encoding="utf-8-sig", override=True)

from backend.db import DatabaseError, SiengeDatabase  # noqa: E402


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    db = SiengeDatabase()
    runtime = ROOT / "runtime"
    runtime.mkdir(exist_ok=True)

    try:
        print("1/4 Testando conexão com o PostgreSQL...")
        health = db.health()
        write_json(runtime / "health.json", health)
        print(f"Banco: {health.get('database')} | usuário: {health.get('db_user')} | latência: {health.get('latencyMs')} ms")

        print("\n2/4 Analisando tabelas, views, colunas e relacionamentos...")
        report = db.schema_report()
        schema_output = runtime / "schema_report.json"
        write_json(schema_output, report)
        selected = report.get("selectedSource") or {}
        print(f"Fonte sugerida: {selected.get('schema')}.{selected.get('table')}")
        print(f"Confiança estrutural: {report.get('confidence')}%")
        print(f"Campos mapeados: {', '.join(sorted(report.get('mappedFields', {}).keys()))}")
        print(f"Relatório salvo em: {schema_output}")

        print("\n3/4 Gerando resumo legível dos principais candidatos...")
        lines = [
            "DIAGNÓSTICO DE FONTES DO BACKUP SIENGE",
            "======================================",
            f"Fonte sugerida: {selected.get('schema')}.{selected.get('table')}",
            f"Confiança: {report.get('confidence')}%",
            "",
            "Mapeamento selecionado:",
        ]
        for field, info in sorted((report.get("mappedFields") or {}).items()):
            lines.append(f"- {field}: alias t{info.get('tableAlias')} / coluna {info.get('column')}")
        lines.extend(["", "Principais tabelas/views candidatas:"])
        for index, candidate in enumerate(report.get("candidates", [])[:20], start=1):
            lines.append(
                f"{index:02d}. {candidate.get('schema')}.{candidate.get('table')} "
                f"[{candidate.get('kind')}] score={candidate.get('score')} "
                f"estrutura={candidate.get('structuralScore')} dados={candidate.get('dataScore')} "
                f"campos={','.join(candidate.get('mappedFields') or [])}"
            )
        summary_output = runtime / "schema_summary.txt"
        summary_output.write_text("\n".join(lines), encoding="utf-8")
        print(f"Resumo salvo em: {summary_output}")

        print("\n4/4 Tentando carregar exclusivamente os dados reais...")
        try:
            data = db.dashboard_data(force=True)
            preview = {
                "source": data.get("source"),
                "recordsRead": data.get("recordsRead"),
                "recordsReturned": data.get("recordsReturned"),
                "registeredClientCount": data.get("registeredClientCount"),
                "clientCatalogSource": data.get("clientCatalogSource"),
                "discovery": data.get("discovery"),
                "skipped": data.get("skipped"),
                "installmentPreview": (data.get("installments") or [])[:30],
                "clientCatalogPreview": (data.get("clientCatalog") or [])[:30],
            }
            preview_output = runtime / "real_data_preview.json"
            write_json(preview_output, preview)
            print(f"Registros lidos: {data.get('recordsRead')}")
            print(f"Parcelas normalizadas: {data.get('recordsReturned')}")
            print(f"Clientes cadastrados identificados: {data.get('registeredClientCount')}")
            print(f"Amostra real salva em: {preview_output}")
        except DatabaseError as exc:
            error_output = runtime / "dashboard_error.txt"
            error_output.write_text(str(exc), encoding="utf-8")
            print(f"BLOQUEADO PARA EVITAR DADOS INCORRETOS: {exc}")
            print(f"Detalhe salvo em: {error_output}")

        print("\nDiagnóstico concluído. Nenhum dado fictício foi utilizado.")
        return 0
    except DatabaseError as exc:
        error_output = runtime / "connection_error.txt"
        error_output.write_text(str(exc), encoding="utf-8")
        print(f"ERRO: {exc}", file=sys.stderr)
        print(f"Detalhe salvo em: {error_output}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
