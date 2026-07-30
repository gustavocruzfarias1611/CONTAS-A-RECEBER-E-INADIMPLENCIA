from __future__ import annotations

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", encoding="utf-8-sig", override=True)

from backend.db import DatabaseError, SiengeDatabase  # noqa: E402


def main() -> int:
    runtime = ROOT / "runtime"
    runtime.mkdir(exist_ok=True)
    db = SiengeDatabase()

    try:
        print("1/3 Validando conexao e consulta SQL mapeada...")
        data = db.dashboard_data(force=True)
        print(f"Fonte: {data.get('source')}")
        print(f"Registros lidos: {data.get('recordsRead')}")
        print(f"Parcelas retornadas: {data.get('recordsReturned')}")
        print(f"Clientes cadastrados: {data.get('registeredClientCount')}")

        installments = data.get("installments") or []
        works = sorted({str(row.get("work") or "").strip() for row in installments if row.get("work")})
        enterprises = sorted({str(row.get("enterprise") or "").strip() for row in installments if row.get("enterprise")})
        contracts = {str(row.get("contract") or "").strip() for row in installments if row.get("contract")}
        clients = {str(row.get("clientId") or "").strip() for row in installments if row.get("clientId")}
        overdue = [row for row in installments if row.get("status") in ("Vencida", "Pago parcialmente")]

        print("\n2/3 Resumo da base real:")
        print(f"Clientes com movimentacao: {len(clients)}")
        print(f"Contratos/titulos: {len(contracts)}")
        print(f"Obras/empreendimentos: {len(works)}")
        print(f"Parcelas vencidas: {len(overdue)}")
        if works:
            print("Obras localizadas:")
            for name in works[:30]:
                print(f"- {name}")
            if len(works) > 30:
                print(f"- ... e mais {len(works) - 30}")

        summary = {
            "source": data.get("source"),
            "recordsRead": data.get("recordsRead"),
            "recordsReturned": data.get("recordsReturned"),
            "registeredClientCount": data.get("registeredClientCount"),
            "clientsWithFinancialMovement": len(clients),
            "contractsOrTitles": len(contracts),
            "worksCount": len(works),
            "enterpriseCount": len(enterprises),
            "overdueInstallments": len(overdue),
            "works": works,
            "skipped": data.get("skipped"),
            "discovery": data.get("discovery"),
        }
        output = runtime / "consulta_real_resumo.json"
        output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n3/3 Resumo sem dados pessoais salvo em: {output}")
        print("Consulta real validada. Agora execute start_windows.bat.")
        return 0
    except DatabaseError as exc:
        output = runtime / "consulta_real_erro.txt"
        output.write_text(str(exc), encoding="utf-8")
        print(f"ERRO: {exc}", file=sys.stderr)
        print(f"Detalhe salvo em: {output}", file=sys.stderr)
        return 2
    except Exception as exc:
        output = runtime / "consulta_real_erro.txt"
        output.write_text(repr(exc), encoding="utf-8")
        print(f"ERRO INESPERADO: {exc}", file=sys.stderr)
        print(f"Detalhe salvo em: {output}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
