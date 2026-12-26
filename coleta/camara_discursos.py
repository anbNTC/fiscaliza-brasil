"""Câmara dos Deputados · discursos de cada deputado em exercício desde fevereiro de 2023, com o link oficial do vídeo.
Fonte: dadosabertos.camara.leg.br/api/v2/deputados/{id}/discursos (campos urlVideo, urlAudio, urlTexto, sumario, keywords).
Grava em c/{UF}.json o campo "disc": {"n", "ano": {ano: n}, "tipos": {tipo: n}, "kw": [[assunto, n]],
  "ult": [[data, tipo, resumo, link, "v" vídeo do discurso / "s" vídeo da sessão / "" texto, link do texto, hora]]}.
É pesado (centenas de páginas): roda de novo só quando a última coleta tem 6 dias ou mais (ou com FORCA=1).
Se a Câmara falhar para um deputado, o "disc" antigo dele fica."""
import os, json, re, time, datetime
from collections import Counter, defaultdict
from pathlib import Path
import requests

D = Path(__file__).resolve().parents[1] / "site" / "data"
MARCA = D / "_disc_camara.txt"
H = {"user-agent": "Mozilla/5.0 (FiscalizaBrasil/1.0; +https://fiscalizaja.com.br)", "accept": "application/json"}
S = requests.Session(); S.headers.update(H)
S.mount("https://", requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8))
API = "https://dadosabertos.camara.leg.br/api/v2"
GENERICO = {"discurso", "comentário", "defesa", "registro", "crítica", "câmara dos deputados", "brasil", "governo federal", "projeto de lei", "votação",
            "aprovação", "orientação de bancada", "encaminhamento de votação", "deputado", "sessão", "plenário", "requerimento", "importância", "apoio",
            "pedido", "elogio", "homenagem", "proposta", "parecer", "emenda", "matéria", "pauta", "voto favorável", "voto contrário", "maioria parlamentar",
            "minoria parlamentar", "substitutivo", "projeto de lei ordinária", "medida provisória", "proposta de emenda à constituição"}


def get(u, params=None):
    for k in range(4):
        try:
            r = S.get(u, params=params, timeout=90)
            if r.status_code == 404: return None
            if r.ok: return r.json()
        except Exception as e: print(u, repr(e)[:100], flush=True)
        time.sleep(4 * (k + 1))
    raise RuntimeError("Câmara não respondeu: " + u)


def discursos(idd):
    hoje = datetime.date.today().isoformat()
    tipos = Counter(); anos = Counter(); kw = Counter(); n = 0; ult = []
    pag = 1
    while True:
        j = get(f"{API}/deputados/{idd}/discursos", {"dataInicio": "2023-02-01", "dataFim": hoje, "ordenarPor": "dataHoraInicio", "ordem": "DESC", "itens": 100, "pagina": pag}) or {}
        L = j.get("dados") or []
        for x in L:
            n += 1; data = (x.get("dataHoraInicio") or "")[:10]; anos[data[:4]] += 1
            tipo = (x.get("tipoDiscurso") or "Outros").strip(); tipos[tipo] += 1
            for t in re.split(r"[,;.\n]", x.get("keywords") or ""):
                t = t.strip()
                if 3 < len(t) < 40 and t.lower() not in GENERICO: kw[t[:1].upper() + t[1:].lower()] += 1
            if len(ult) < 12:
                # vídeo: o do discurso, se a Câmara mandar; senão a página oficial da sessão (evento), que tem o vídeo completo
                v = (x.get("urlVideo") or "").strip(); tx = (x.get("urlTexto") or "").strip()
                ev = re.search(r"/eventos/(\d+)", x.get("uriEvento") or ""); hora = (x.get("dataHoraInicio") or "")[11:16]
                if v: link, tipo_l = v, "v"
                elif ev: link, tipo_l = f"https://www.camara.leg.br/evento-legislativo/{ev.group(1)}", "s"
                else: link, tipo_l = tx, ""
                ult.append([data, tipo, " ".join((x.get("sumario") or "").split())[:220], link, tipo_l, tx if link != tx else "", hora])
        if len(L) < 100 or pag >= 30: break
        pag += 1; time.sleep(0.25)
    return {"n": n, "ano": dict(sorted(anos.items())), "tipos": dict(tipos.most_common()), "kw": [[k, v] for k, v in kw.most_common(12)], "ult": ult}


def sessoes_plenario(datas):
    """Sessões do Plenário (órgão 180) nos meses dos discursos: {data: [(hora início, link do vídeo, página do evento)]}.
    O link do vídeo é o "urlRegistro" do evento (YouTube oficial da Câmara), quando a Câmara informa."""
    meses = sorted({d[:7] for d in datas if d}); out = defaultdict(list)
    for m in meses:
        a, b = int(m[:4]), int(m[5:]); fim = (datetime.date(a + (b == 12), b % 12 + 1, 1) - datetime.timedelta(days=1)).isoformat()
        pag = 1
        while True:
            try: j = get(f"{API}/eventos", {"idOrgao": 180, "dataInicio": m + "-01", "dataFim": fim, "itens": 100, "pagina": pag, "ordem": "ASC", "ordenarPor": "dataHoraInicio"}) or {}
            except Exception as e: print("eventos", m, repr(e)[:80]); break
            L = j.get("dados") or []
            for ev in L:
                ini = ev.get("dataHoraInicio") or ""
                if not ini: continue
                out[ini[:10]].append((ini[11:16], (ev.get("urlRegistro") or "").strip(), f"https://www.camara.leg.br/evento-legislativo/{ev.get('id')}"))
            if len(L) < 100: break
            pag += 1; time.sleep(0.2)
        time.sleep(0.2)
    for d in out: out[d].sort()
    return out


def liga_sessao(u, S):
    """Põe no discurso o vídeo da sessão do Plenário em que ele foi feito (a última que começou antes da fala)."""
    if u[4] == "v" or not u[0]: return
    evs = S.get(u[0]) or []
    if not evs: return
    hora = u[6] or "23:59"
    cand = [e for e in evs if e[0] <= hora] or evs[:1]
    ini, yt, pg = cand[-1]
    tx = u[5] or (u[3] if u[4] == "" else "")
    u[3], u[4], u[5] = (yt or pg), "s", tx


def main():
    if os.environ.get("FORCA") != "1" and MARCA.exists():
        try:
            dias = (datetime.date.today() - datetime.date.fromisoformat(MARCA.read_text().strip())).days
            if dias < 6: print(f"Discursos da Câmara coletados há {dias} dia(s): fica para depois."); return
        except Exception: pass
    BR = json.load(open(D / "br.json")); por_uf = defaultdict(dict); erros = 0; com_video = 0
    from concurrent.futures import ThreadPoolExecutor
    def um(d):
        try: return d, discursos(str(d[0])), None
        except Exception as e: return d, None, e
    # 4 deputados ao mesmo tempo (a API da Câmara aguenta; cada um ainda espera entre as páginas)
    with ThreadPoolExecutor(4) as ex:
        for i, (d, x, e) in enumerate(ex.map(um, BR["dep"])):
            if x is None: print(d[1], repr(e)[:120]); erros += 1; continue
            por_uf[d[3]][str(d[0])] = x; com_video += any(u[4] in ("v", "s") for u in x["ult"])
            if i % 100 == 99: print(i + 1, "deputados", flush=True)
    S = sessoes_plenario({u[0] for v in por_uf.values() for x in v.values() for u in x["ult"]})
    print("Sessões do Plenário encontradas:", sum(len(v) for v in S.values()), "· com vídeo no YouTube:", sum(1 for v in S.values() for e in v if e[1]))
    for v in por_uf.values():
        for x in v.values():
            for u in x["ult"]: liga_sessao(u, S)
    com_video = sum(1 for v in por_uf.values() for x in v.values() if any(u[4] in ("v", "s") for u in x["ult"]))
    n = 0
    for uf, novos in por_uf.items():
        p = D / "c" / f"{uf}.json"
        try: X = json.load(open(p))
        except Exception: continue
        for k, v in novos.items():
            if k in X: X[k]["disc"] = v; n += 1
        json.dump(X, open(p, "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"Discursos: {n} deputados atualizados · {com_video} com vídeo oficial nos últimos discursos · {erros} falhas")
    if n and erros < 50: MARCA.write_text(datetime.date.today().isoformat())


if __name__ == "__main__":
    main()
