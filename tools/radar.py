"""Radar: o que fugiu do normal nos dados (para pauta de vídeos e para a página #/radar). Só lê os arquivos do site; nada é inventado.
1) Votou contra o próprio partido nas votações dos últimos 14 dias (Câmara e Senado).
2) Votações apertadas dos últimos 14 dias e quem não registrou voto nelas.
3) Gasto de cota fora da curva no ano: categoria em que o parlamentar gastou 3 vezes ou mais a média dos colegas da mesma Casa.
4) Patrimônio declarado ao TSE que mais cresceu entre a primeira e a última eleição disputada.
Saída: site/data/radar.json."""
import json, glob, datetime, statistics
from collections import defaultdict
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "site" / "data"
HOJE = datetime.date.today(); LIM = (HOJE - datetime.timedelta(days=14)).isoformat(); ANO = str(HOJE.year)
brl = lambda v: "R$ " + f"{v:,.0f}".replace(",", ".")

def main():
    BR = json.load(open(D / "br.json"))
    dep = {str(d[0]): d for d in BR["dep"]}; sen = {str(s[0]): s for s in BR["sen"]}
    VC = json.load(open(D / "camara_votacoes.json")); VS = json.load(open(D / "senado_votacoes.json"))
    C = {}; S = {}
    for f in glob.glob(str(D / "c" / "*.json")): C.update(json.load(open(f)))
    for f in glob.glob(str(D / "s" / "*.json")): S.update(json.load(open(f)))
    itens = []

    # 1) contra o partido, votações recentes
    for casa, VL, X, P, tit, emt in (("C", VC, C, dep, 5, 6), ("S", VS, S, sen, 2, 3)):
        rec = [i for i, x in enumerate(VL) if x[1] >= LIM]
        for pid, x in X.items():
            if pid not in P or not x.get("fp"): continue
            contra = [i for i in rec if i < len(x["fp"]) and x["fp"][i] == "r"]
            if not contra: continue
            p = P[pid]; nome, part, uf = (p[1], p[2], p[3]) if casa == "C" else (p[1], p[3], p[4])
            vs = [{"data": VL[i][1], "votacao": VL[i][tit] or "Votação", "ementa": (VL[i][emt] or "")[:200], "link": f"/votacao/{casa}/{i}/{uf}"} for i in contra[-3:]]
            itens.append({"tipo": "contra_partido", "peso": len(contra), "data": vs[-1]["data"], "titulo": f"{nome} ({part}-{uf}) votou contra o próprio partido {len(contra)} {'vez' if len(contra) == 1 else 'vezes'} nos últimos 14 dias",
                          "texto": "; ".join(dict.fromkeys(f"{v['votacao']} ({v['data'][8:10]}/{v['data'][5:7]})" for v in vs)), "link": f"/p/{'c' if casa == 'C' else 's'}/{pid}", "votacoes": vs,
                          "fonte": "Câmara dos Deputados e Senado Federal · Dados Abertos (orientação do partido no dia da votação)"})

    # 2) votações apertadas recentes e ausentes
    for i, x in enumerate(VC):
        if x[1] < LIM or x[3] + x[4] < 250 or abs(x[3] - x[4]) > 40: continue
        aus = [(dep[pid][1], dep[pid][2], dep[pid][3]) for pid, c in C.items() if pid in dep and c.get("v") and i < len(c["v"]) and c["v"][i] == "-"]
        porpart = defaultdict(int)
        for _, part, _ in aus: porpart[part] += 1
        itens.append({"tipo": "apertada", "peso": 100 - abs(x[3] - x[4]), "data": x[1], "titulo": f"Câmara: placar apertado em {x[5] or 'votação'} ({x[3]} a {x[4]}) e {len(aus)} deputados sem voto registrado",
                      "texto": (x[6] or "")[:220] + " · Sem voto registrado por partido: " + ", ".join(f"{k} {v}" for k, v in sorted(porpart.items(), key=lambda t: -t[1])[:8]),
                      "link": f"/votacao/C/{i}/PR", "ausentes": sorted(aus)[:60], "fonte": "Câmara dos Deputados · Dados Abertos. \"Sem voto registrado\" inclui ausência, licença e missão; os dados não dizem o motivo."})

    # 3) cota fora da curva no ano
    for casa, X, P in (("C", C, dep), ("S", S, sen)):
        cat = defaultdict(list)
        for pid, x in X.items():
            for k, v in ((x.get("cota") or {}).get("a") or {}).get(ANO, {}).items(): cat[k].append((v, pid))
        for k, L in cat.items():
            if len(L) < 10: continue
            media = statistics.mean(v for v, _ in L)
            for v, pid in L:
                if v >= 3 * media and v >= 60000 and pid in P:
                    p = P[pid]; nome, part, uf = (p[1], p[2], p[3]) if casa == "C" else (p[1], p[3], p[4])
                    itens.append({"tipo": "cota", "peso": v / media, "data": HOJE.isoformat(), "titulo": f"{nome} ({part}-{uf}) gastou {brl(v)} em \"{k.rstrip('.')}\" em {ANO}, {v / media:.1f} vezes a média dos colegas",
                                  "texto": f"Média da {'Câmara' if casa == 'C' else 'do Senado'} nessa categoria: {brl(media)} por parlamentar que usou.", "link": f"/p/{'c' if casa == 'C' else 's'}/{pid}",
                                  "fonte": "Cota parlamentar · Câmara dos Deputados e Senado Federal, dados abertos (valores reembolsados)"})

    # 4) patrimônio que mais cresceu (deputados federais em exercício)
    pats = []
    for pid, x in C.items():
        pl = [p for p in (x.get("pat") or []) if p and p[-1]]
        if pid not in dep or len(pl) < 2: continue
        a, b = pl[0], pl[-1]
        if a[-1] >= 100000 and b[-1] - a[-1] >= 1000000: pats.append((b[-1] / a[-1], pid, a, b))
    for r, pid, a, b in sorted(pats, reverse=True)[:10]:
        d = dep[pid]
        itens.append({"tipo": "patrimonio", "peso": r, "data": HOJE.isoformat(), "titulo": f"{d[1]} ({d[2]}-{d[3]}): patrimônio declarado foi de {brl(a[-1])} em {a[0]} para {brl(b[-1])} em {b[0]}",
                      "texto": f"Aumento de {100 * (r - 1):.0f}% no valor declarado pelo próprio candidato ao TSE, sem correção pela inflação. Declarar mais bens não é irregularidade por si só.",
                      "link": f"/p/c/{pid}", "fonte": "TSE · Dados Abertos (bens declarados no registro da candidatura)"})

    ordem = {"apertada": 0, "contra_partido": 1, "cota": 2, "patrimonio": 3}
    itens.sort(key=lambda t: (ordem[t["tipo"]], -t["peso"]))
    porTipo = defaultdict(list)
    for t in itens: porTipo[t["tipo"]].append(t)
    out = {"gerado": HOJE.isoformat(), "janela": LIM, "itens": porTipo["apertada"][:6] + porTipo["contra_partido"][:15] + porTipo["cota"][:12] + porTipo["patrimonio"][:10]}
    json.dump(out, open(D / "radar.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({k: len(v) for k, v in porTipo.items()}, ensure_ascii=False))

if __name__ == "__main__":
    main()
