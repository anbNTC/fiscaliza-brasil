"""Estado dos dados: para cada fonte, quando foi a última atualização gravada no site e se está em dia.
Lê as datas que os próprios arquivos de dados guardam (campo "gerado" e afins), sem acessar nenhum site.
Saída: site/data/status.json, mostrado na página "Estado dos dados" (#/dados). Roda no fim da coleta diária."""
import json, glob, datetime
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "site" / "data"
HOJE = datetime.date.today()
UFN = {}
try: UFN = {k: v["nome"] for k, v in json.load(open(D / "br.json"))["ufs"].items()}
except Exception: pass
# avisos de mudança na própria fonte, que a data sozinha não explica
AVISOS = {("emendas_est", "GO"): "Em 23/11/2026 o governo de Goiás retirou do portal de dados abertos os arquivos de emendas de 2024 a 2026; o site mantém a última versão completa.",
          ("gabg", "GO"): "A folha de novembro de 2026 mudou o nome dos órgãos; a equipe mostrada é a de agosto de 2026."}

def lê(p):
    try: return json.load(open(p))
    except Exception: return None

def data(s):
    try: return datetime.date.fromisoformat(str(s)[:10])
    except Exception: return None

def item(grupo, nome, fonte, url, quando, limite, obs=""):
    d = data(quando); dias = (HOJE - d).days if d else None
    return {"grupo": grupo, "nome": nome, "fonte": fonte, "url": url, "data": d.isoformat() if d else None, "dias": dias,
            "ok": dias is not None and dias <= limite, "limite": limite, "obs": obs}

def main():
    L = []
    BR = lê(D / "br.json") or {}
    VC = lê(D / "camara_votacoes.json") or []; VS = lê(D / "senado_votacoes.json") or []
    L.append(item("Congresso", "Deputados federais e senadores (cadastro, cota, presença, projetos)", "Câmara dos Deputados e Senado · Dados Abertos", "https://dadosabertos.camara.leg.br", BR.get("gerado"), 3))
    if VC: L.append(item("Congresso", f"Votações nominais da Câmara ({len(VC)} desde 2023)", "Câmara dos Deputados · Dados Abertos", "https://dadosabertos.camara.leg.br", max(x[1] for x in VC), 21,
                         "A data é a da última votação nominal do Plenário; em recesso não há votação."))
    if VS: L.append(item("Congresso", f"Votações nominais do Senado ({len(VS)} desde 2023)", "Senado Federal · Dados Abertos", "https://legis.senado.leg.br/dadosabertos", max(x[1] for x in VS), 21,
                         "A data é a da última votação nominal do Plenário; em recesso não há votação."))
    for f, nome, fonte, url, lim in [("partidos.json", "Partidos e posição das bancadas", "Câmara, Senado e TSE", "https://dadosabertos.tse.jus.br", 3),
                                     ("semana.json", "Resumo da semana no Congresso", "Câmara e Senado", "https://dadosabertos.camara.leg.br", 8),
                                     ("pautas.json", "Pauta do Plenário", "Câmara e Senado", "https://dadosabertos.camara.leg.br", 3),
                                     ("congresso.json", "Calendário do Congresso", "Câmara e Senado", "https://www.camara.leg.br", 40),
                                     ("stf.json", "Agenda do STF", "Supremo Tribunal Federal", "https://portal.stf.jus.br", 40),
                                     ("governos.json", "Governos lado a lado (indicadores)", "Banco Central e IBGE", "https://dadosabertos.bcb.gov.br", 45)]:
        j = lê(D / f) or {}
        L.append(item("Congresso e país", nome, fonte, url, j.get("gerado"), lim))
    for f in sorted(glob.glob(str(D / "est" / "*.json"))):
        j = lê(f) or {}; uf = Path(f).stem
        L.append(item("Assembleias estaduais", f"Assembleia Legislativa · {UFN.get(uf, uf)}", j.get("fonte", ""), j.get("url", ""), j.get("gerado"), 7))
    for f in sorted(glob.glob(str(D / "emendas_est" / "*.json"))):
        j = lê(f) or {}; uf = Path(f).stem
        L.append(item("Emendas estaduais", f"Emendas de deputados estaduais · {UFN.get(uf, uf)}", j.get("fonte", ""), j.get("url", ""), j.get("gerado"), 7, AVISOS.get(("emendas_est", uf), "")))
    for f in sorted(glob.glob(str(D / "gabg" / "*.json"))):
        j = lê(f) or {}; uf = Path(f).stem
        L.append(item("Governadores", f"Equipe do governador e do vice · {UFN.get(uf, uf)} (folha de {j.get('competencia', '?')})", j.get("fonte", ""), j.get("url", ""), j.get("gerado"), 40, AVISOS.get(("gabg", uf), "")))
    I = lê(D / "cam" / "index.json") or {}
    if I:
        ds = [data(v[5]) for v in I.values() if len(v) > 5 and data(v[5])]
        recentes = sum(1 for d in ds if (HOJE - d).days <= 14)
        L.append(item("Municípios", f"Câmaras municipais com dados ({len(I)}; {recentes} atualizadas nos últimos 14 dias)", "SAPL do Interlegis, SPLegis e Câmara sem Papel", "https://www.interlegis.leg.br",
                      max(ds).isoformat() if ds else None, 3, "Cada câmara é renovada em rodízio; as maiores, toda semana."))
    pref = []
    for f in glob.glob(str(D / "gabm" / "*.json")):
        j = lê(f) or {}
        if "pref" in j or any(k in (j.get("dep") or {}) for k in ("p", "v")): pref.append(data(j.get("gerado")))
    pref = [d for d in pref if d]
    if pref: L.append(item("Municípios", f"Equipe do gabinete do prefeito ({len(pref)} prefeituras)", "Portais de transparência e dados abertos das prefeituras", "", max(pref).isoformat(), 40))
    G = lê(D / "gab" / "PR.json") or {}
    L.append(item("Congresso", "Pessoas lotadas nos gabinetes dos deputados", "Câmara dos Deputados · Dados Abertos", "https://dadosabertos.camara.leg.br", G.get("gerado"), 7))
    V = lê(D / "vm" / "PR.json") or {}
    L.append(item("Eleições", "Votos por município (TSE)", "TSE · Dados Abertos", "https://dadosabertos.tse.jus.br", V.get("gerado"), 40))
    CP = sorted(glob.glob(str(D / "camp" / "*.json")))
    if CP: L.append(item("Eleições", "Contas de campanha (TSE)", "TSE · Dados Abertos", "https://dadosabertos.tse.jus.br", (lê(CP[0]) or {}).get("gerado"), 40))
    C = lê(D / "_coleta.json") or {}
    falhas = [k for k, v in (C.get("etapas") or {}).items() if v not in ("success", "skipped")]
    out = {"gerado": HOJE.isoformat(), "coleta": (C.get("quando") or "")[:16].replace("T", " "), "falhas": falhas, "itens": L,
           "resumo": {"total": len(L), "em_dia": sum(1 for x in L if x["ok"]), "atrasados": [x["nome"] for x in L if not x["ok"]]}}
    json.dump(out, open(D / "status.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(out["resumo"], ensure_ascii=False))

if __name__ == "__main__":
    main()
