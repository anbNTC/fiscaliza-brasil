"""Gabinete do prefeito e do vice nas Prefeituras que publicam a folha com nome e lotação em dados abertos (arquivo CSV).
Uma entrada por cidade em PREF abaixo. Cada uma diz onde está o conjunto de dados (CKAN) e como reconhecer o gabinete.
Saída: junta em site/data/gabm/{ue}.json (chaves "p" e "v"), igual às outras fontes de gabinete."""
import csv, io, json, re, sys, time, datetime, unicodedata
from collections import Counter
from pathlib import Path
import requests
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gabinetes_elotech import grava

H = {"user-agent": "Mozilla/5.0 (FiscalizaBrasil/1.0; +https://fiscalizaja.com.br)"}
HOJE = datetime.date.today()
PREF = [
    {"cidade": "Belo Horizonte", "uf": "MG", "ue": "41238", "ckan": "https://ckan.pbh.gov.br", "pacote": "relatorio-do-funcionalismo-publico-administracao-direta",
     "pagina": "https://dados.pbh.gov.br/dataset/relatorio-do-funcionalismo-publico-administracao-direta",
     "nome": "NOME", "cargo": "CARGO", "lot": ["ORGAO", "UNIDADE DE LOTACAO"], "valor": "REMUNERACAO TOTAL"},
    # Recife: um arquivo por ano, com a coluna do mês; ficamos com o mês mais recente do arquivo.
    {"cidade": "Recife", "uf": "PE", "ue": "25313", "ckan": "https://dados.recife.pe.gov.br", "pacote": "servidores",
     "pagina": "https://dados.recife.pe.gov.br/dataset/servidores",
     "nome": "nsalsenome", "cargo": "nsalsecarg", "lot": ["esalseunidade"], "valor": "vsalseprov", "liq": "vsalseliqd",
     "ano": "asalseanoo", "mes": "asalsemess"},
    # São Paulo: um CSV por mês ("Remuneração do Funcionalismo"); os nomes dos arquivos mudaram ao longo dos anos, então vale o mais recente publicado.
    {"cidade": "São Paulo", "uf": "SP", "ue": "71072", "ckan": "https://dados.prefeitura.sp.gov.br", "pacote": "remuneracao-servidores-prefeitura-de-sao-paulo",
     "pagina": "https://dados.prefeitura.sp.gov.br/dataset/remuneracao-servidores-prefeitura-de-sao-paulo", "br": True, "ordem": "created",
     "nome": "Nome completo", "cargo": "Cargo em Comissão", "cargo2": "Cargo Base", "lot": ["Unidade"], "valor": "Remuneração Bruta"},
    # Porto Alegre: a Prefeitura publica cargo e salário, mas no lugar do nome há só um código. Mostramos o cargo; o órgão "GP" é o Gabinete do Prefeito.
    {"cidade": "Porto Alegre", "uf": "RS", "ue": "88013", "ckan": "https://dadosabertos.poa.br", "pacote": "folha-de-pagamento-servidores-ativos",
     "pagina": "https://dadosabertos.poa.br/dataset/folha-de-pagamento-servidores-ativos", "semnome": True,
     "nome": "nome_cargo", "cargo": "nome_cargo", "lot": ["origem"], "gabp": r"^GP$", "vicep": r"^$",
     "valor": ["remuneracao_basica", "remuneracao_eventual"], "desc": ["deducoes_obrigatorias", "abate_teto"], "anomes": "competencia", "extra": "tipovinc"},
]
# Curitiba: portal próprio (não é CKAN); um CSV por mês com uma linha por evento da folha (vantagem ou desconto), e os totais
# da pessoa repetidos em cada linha. "porevento" faz contar cada pessoa uma vez só.
PREF.append({"cidade": "Curitiba", "uf": "PR", "ue": "75353", "arquivos": "curitiba", "pagina": "https://dadosabertos.curitiba.pr.gov.br/conjuntodado/detalhe?chave=CB9CBEB2-1C2C-48BA-A632-25EDCB766744",
             "nome": "NOME", "cargo": "CARGO", "lot": ["LOTACAO"], "valor": "TOT_VANTAGENS", "liq": "TOTAL_LIQUIDO", "ano": "ANO", "mes": "MES", "porevento": True})

def arquivo_curitiba():
    """o mais recente da lista de arquivos do conjunto "Relações de servidores, cargos e encargos" (Secretaria de Gestão de Pessoal)"""
    import html as _h
    j = requests.get("https://dadosabertos.curitiba.pr.gov.br/ConjuntoDado/DownloadArquivos/", params={"conjuntoDadoChave": "cb9cbeb2-1c2c-48ba-a632-25edcb766744",
                     "conjuntoDadoExtensao": "377f4e23-0e4f-4f11-954f-ae06ba689558", "pagina": 1, "tamanhoPagina": 50}, headers={**H, "x-requested-with": "XMLHttpRequest"}, timeout=90).json()
    ls = sorted(re.findall(r"href='(https://mid-dadosabertos\.curitiba\.pr\.gov\.br/[^']+Base_de_Dados\.csv)'", _h.unescape(j.get("tabela") or "")), reverse=True)
    return {"url": ls[0], "name": ls[0].rsplit("/", 1)[-1]} if ls else None

GABP = re.compile(r"GABINETE\s+DO\s+PREFEITO|GAB\.?\s*(DO\s+)?PREFEITO|VICE[\s-]*PREFEIT", re.I)
def num(s):
    """número em formato brasileiro (1.234,56) ou com ponto decimal; texto que não é número (ex.: linha separadora "---") vale 0"""
    try: return float(re.sub(r"[^\d,.-]", "", str(s or "0")).replace(".", "").replace(",", ".") or 0) if "," in str(s or "") else float(re.sub(r"[^\d.-]", "", str(s or "0")) or 0)
    except ValueError: return 0.0
MESES = {m: i + 1 for i, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split())}

def get(u, js=True, br=False):
    if br:
        import saida_br
        r = saida_br.get(u, headers={"accept": "application/json"}, timeout=180, tentativas=4)
        return (r.json() if js else r.content) if r is not None and r.ok else None
    for k in range(4):
        try:
            r = requests.get(u, headers=H, timeout=300)
            if r.ok: return r.json() if js else r.content
            print(u, r.status_code, flush=True)
        except Exception as e: print(u, repr(e)[:120], flush=True)
        time.sleep(6 * (k + 1))

def texto(b):
    """UTF-8 quando o arquivo é UTF-8 de verdade; senão Latin-1 (Windows-1252)."""
    try: return b.decode("utf-8-sig")
    except UnicodeDecodeError: return b.decode("cp1252", "replace")

def baixa(u, br=False):
    """Baixa arquivos grandes em partes: se a conexão cair no meio, continua de onde parou (cabeçalho Range)."""
    if br:   # pela saída do Brasil (sites que não respondem a acessos de fora do país)
        import saida_br
        r = saida_br.get(u, headers={"accept": "*/*"}, timeout=600, tentativas=4)
        return r.content if r is not None and r.ok else None
    buf = bytearray(); total = None
    for k in range(8):
        try:
            h = dict(H); h["accept-encoding"] = "identity"
            if buf: h["range"] = f"bytes={len(buf)}-"
            with requests.get(u, headers=h, timeout=300, stream=True) as r:
                if r.status_code not in (200, 206): print(u, r.status_code, flush=True); time.sleep(6 * (k + 1)); continue
                if buf and r.status_code == 200: buf = bytearray()   # o servidor não aceita continuar: recomeça
                if total is None: total = int(r.headers.get("content-length") or 0) + len(buf) or None
                for ch in r.iter_content(1 << 20): buf += ch
            if not total or len(buf) >= total: return bytes(buf)
        except Exception as e: print("download interrompido em", len(buf), "bytes:", repr(e)[:100], flush=True)
        time.sleep(5 * (k + 1))
    return bytes(buf) if buf and (not total or len(buf) >= total) else None

def recente(res, ordem=None):
    """Escolhe o arquivo do mês mais recente pelo nome (ex.: ...-08-2025.csv) ou pela data de criação."""
    def chave(r):
        s = (r.get("name") or "") + " " + (r.get("url") or "")
        m = re.search(r"(\d{2})[-_/](20\d\d)", s) or re.search(r"(20\d\d)[-_/](\d{2})", s)
        if m:
            a, b = m.groups(); return (int(b), int(a)) if len(a) == 2 else (int(a), int(b))
        m = re.search(r"\b(20\d\d)\b", s)
        return (int(m.group(1)), 0) if m else (0, 0)
    cs = [r for r in res if (r.get("format") or "").upper() == "CSV" or (r.get("url") or "").lower().endswith(".csv")]
    if ordem == "created": return max(cs, key=lambda r: r.get("created") or "") if cs else None
    return max(cs, key=lambda r: (chave(r), r.get("created") or "")) if cs else None

def uma(c):
    if c.get("arquivos") == "curitiba": r = arquivo_curitiba()
    else:
        j = get(f'{c["ckan"]}/api/3/action/package_show?id={c["pacote"]}', br=c.get("br"))
        if not j or not j.get("success"): return "conjunto de dados indisponível"
        r = recente([x for x in j["result"].get("resources") or [] if not re.search(r"inativ|aposent|pension", (x.get("name") or "") + (x.get("url") or ""), re.I)], c.get("ordem"))
    if not r: return "sem arquivo CSV"
    b = baixa(r["url"], c.get("br"))
    if not b: return "arquivo indisponível"
    txt = texto(b)
    sep = ";" if txt[:2000].count(";") > txt[:2000].count(",") else ","
    sa = lambda x: unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().strip().upper()
    rd = csv.DictReader(io.StringIO(txt), delimiter=sep); cols = {sa(k): k for k in (rd.fieldnames or [])}
    col = lambda nome: cols.get(sa(nome))
    out = {"p": [], "v": []}; n = 0; gabs = Counter(); topo = (0, 0)
    def per(row):
        if c.get("anomes"):
            m = re.match(r"(20\d\d)-?(\d\d)", row.get(col(c["anomes"])) or ""); return (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        return (int(num(row.get(col(c["ano"])))), int(num(row.get(col(c["mes"]))))) if c.get("mes") else (0, 0)
    gp = re.compile(c["gabp"], re.I) if c.get("gabp") else GABP; vp = re.compile(c.get("vicep") or r"VICE", re.I)
    soma = lambda row, ks: sum(num(row.get(col(k))) for k in (ks if isinstance(ks, list) else [ks]))
    for row in rd:
        n += 1; pr = per(row); topo = max(topo, pr)
        lot = " · ".join((row.get(col(k)) or "").strip() for k in c["lot"] if col(k))
        if re.search(r"GAB|PREFEIT", lot, re.I): gabs[lot] += 1
        if not gp.search(lot): continue
        cg = (row.get(col(c["cargo"])) or "").strip() or ((row.get(col(c["cargo2"])) or "").strip() if c.get("cargo2") else "")
        if re.match(r"^\s*(VICE[\s-]*)?PREFEIT", cg, re.I): continue
        k = "v" if c.get("vicep") != r"^$" and vp.search(lot) else "p"
        if re.match(r"^\s*SERVIDOR(A)?\s+P[UÚ]BLIC", row.get(col(c["nome"])) or "", re.I): continue   # nome protegido por lei (ex.: segurança): não dá para listar
        bruto = soma(row, c["valor"])
        if c.get("semnome"):   # sem nome publicado: mostra o cargo e o vínculo
            lin = [cg.capitalize() or "Cargo não informado", "Nome não publicado pela Prefeitura" + (" · " + (row.get(col(c["extra"])) or "").strip().capitalize() if c.get("extra") else ""), "", round(bruto, 2)]
        else:
            lin = [(row.get(col(c["nome"])) or "").strip().title(), (cg.capitalize() + (" · " + lot.split(" · ")[-1].title() if " · " in lot else "")), "", round(bruto, 2)]
        if c.get("liq"): lin.append(round(num(row.get(col(c["liq"]))), 2))
        elif c.get("desc"): lin.append(round(bruto - soma(row, c["desc"]), 2))
        out[k].append((pr, lin))
    out = {k: [l for pr, l in v if pr == topo] for k, v in out.items()}
    # a mesma pessoa pode ter mais de uma linha no mês (ex.: salário e uma parcela à parte): soma numa linha só
    for k, v in out.items():
        if c.get("semnome"): continue
        jun = {}
        if c.get("porevento"): v = list({tuple(l): l for l in v}.values())   # mesma pessoa, mesmos totais em cada linha de evento: conta uma vez
        for l in v:
            if l[0] in jun: jun[l[0]][3:] = [round(a + b, 2) for a, b in zip(jun[l[0]][3:], l[3:])]
            else: jun[l[0]] = list(l)
        out[k] = list(jun.values())
    # o próprio prefeito e o vice não entram na lista da equipe (em BH o prefeito aparece lotado no próprio gabinete)
    try:
        M = json.load(open(Path(__file__).resolve().parents[1] / "site" / "data" / "uf" / f"{c['uf']}.json"))["mun"][c["ue"]]
        chefes = {sa(P[1] or "") for P in (M[1], M[2]) if P}
    except Exception: chefes = set()
    out = {k: [l for l in v if sa(l[0]) not in chefes] for k, v in out.items()}
    for v in out.values(): v.sort(key=lambda r: -r[3])
    out = {k: v for k, v in out.items() if v}
    comp = re.search(r"(\d{2})[-_]?(20\d\d)", (r.get("url") or "").rsplit("/", 1)[-1]) or re.search(r"(\d{2})[-_/](20\d\d)", (r.get("name") or "") + " " + (r.get("description") or ""))
    comp = f"{comp.group(1)}/{comp.group(2)}" if comp and 1 <= int(comp.group(1)) <= 12 else ""
    m2 = re.search(r"(20\d\d)(0[1-9]|1[0-2])(?:_|\.|$)", (r.get("url") or "").rsplit("/", 1)[-1])   # ex.: mes_ano_folha_202609_...
    if not comp and m2: comp = f"{m2.group(2)}/{m2.group(1)}"
    if topo != (0, 0): comp = f"{topo[1]:02d}/{topo[0]}"
    if out:
        grava(c["ue"], {"_tipo": "pref", "dep": out, "fonte": f"Prefeitura de {c['cidade']} · dados abertos (folha dos servidores)", "url": c["pagina"], "competencia": comp,
                        "obs": f"Remuneração {'bruta e líquida' if c.get('liq') or c.get('desc') else 'total'}{' de ' + comp if comp else ''}, como publicada pela Prefeitura em dados abertos. Só servidores lotados no gabinete do prefeito ou do vice."
                               + (" A Prefeitura não publica o nome dos servidores nesse arquivo, só o cargo e um código no lugar do nome." if c.get("semnome") else "")})
    return {"linhas": n, "gabinete": {k: len(v) for k, v in out.items()}, "arquivo": r.get("name"), "lotacoes_gab": gabs.most_common(12) if not out else []}

LIMITE_CIDADE = 5 * 60   # segundos; um portal lento não pode segurar as outras cidades nem estourar o passo do GitHub


def main():
    import threading
    for c in PREF:
        res = {}
        def roda(c=c, res=res):
            try: res["ok"] = uma(c)
            except Exception as e: res["erro"] = repr(e)[:200]
        t0 = time.time(); th = threading.Thread(target=roda, daemon=True); th.start(); th.join(LIMITE_CIDADE)
        if th.is_alive(): print(c["cidade"], f"portal não respondeu em {LIMITE_CIDADE // 60} min: fica a versão anterior", flush=True)
        elif "erro" in res: print(c["cidade"], "falhou:", res["erro"], flush=True)
        else: print(c["cidade"], res.get("ok"), f"({int(time.time() - t0)} s)", flush=True)

if __name__ == "__main__":
    main()
