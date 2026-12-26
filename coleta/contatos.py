"""Contatos oficiais dos gabinetes (telefone, WhatsApp e e-mail) para o botão de contato na ficha de cada político.
Só usa o que a própria casa publica na página oficial do parlamentar:
  - Câmara dos Deputados (API de Dados Abertos): telefone e e-mail do gabinete
  - Senado (API de Dados Abertos): telefones e e-mail do gabinete
  - Assembleia do Paraná (página de perfil de cada deputado)
  - Câmara Municipal de Curitiba (página de cada vereador)
WhatsApp: só quando a página oficial marca o número como WhatsApp (link wa.me / api.whatsapp ou a palavra "WhatsApp" junto
do número) ou quando o número publicado é de celular (DDD + 9 dígitos começando com 9). Telefone fixo vira só "Ligar".
Gera site/data/contatos.json: { "c/204554": {"w": ["5541999999999"], "t": ["556132155302"], "e": "dep...@camara.leg.br", "f": "Câmara dos Deputados", "u": "https://..."} }
A chave é o mesmo caminho da ficha no site (#/p/<chave>). Não guarda nada além do que é público na página oficial."""
import os, re, sys, json, time, html
from pathlib import Path
import requests
sys.path.insert(0, str(Path(__file__).resolve().parent))
import saida_br

RAIZ = Path(__file__).resolve().parents[1] / "site" / "data"
SAIDA = RAIZ / "contatos.json"
UA = {"user-agent": "Mozilla/5.0 (FiscalizaBrasil/1.0; +https://fiscalizaja.com.br)"}
DEBUG = os.environ.get("DEBUG_CONTATOS") == "1" or "debug" in os.environ.get("PADROES_IN", "")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
GENERICO = re.compile(r"^(ouvidoria|contato|contatos|faleconosco|fale|imprensa|comunicacao|ascom|protocolo|presidencia|sic|esic|transparencia|webmaster|suporte|ti|informatica|noreply|no-reply|gabinete\.presidencia)@", re.I)
FONE = re.compile(r"(?:\+?55[\s.-]*)?(?:\(?\s*(\d{2})\s*\)?[\s.-]*)?(9?\s?\d{4})[\s.-]?(\d{4})(?!\d)")


def digitos(ddd, a, b, ddd_padrao):
    a = a.replace(" ", ""); n = (ddd or ddd_padrao or "") + a + b
    if len(n) not in (10, 11): return None
    if n[0] == "0" or n[2] in "01": return None        # DDD inválido ou número que começa com 0/1
    if len(n) == 11 and n[2] != "9": return None       # 9 dígitos só para celular
    return "55" + n


def celular(n): return len(n) == 13 and n[4] == "9"


def acha_fones(txt, ddd_padrao=""):
    """Números de telefone num texto/HTML, com a marca de WhatsApp quando a página diz isso perto do número."""
    t = html.unescape(txt); out = []
    for m in re.finditer(r'(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp\.com/send/?\?phone=)\+?(\d{10,13})', t, re.I):
        n = m.group(1); n = n if n.startswith("55") else "55" + n
        if len(n) in (12, 13): out.append((n, True))
    limpo = re.sub(r"<[^>]+>", " ", t)
    for m in FONE.finditer(limpo):
        n = digitos(m.group(1), m.group(2), m.group(3), ddd_padrao)
        if not n: continue
        perto = limpo[max(0, m.start() - 60):m.end() + 25].lower()
        if re.search(r"cnpj|cpf|cep|processo|lei|protocolo|matr[ií]cula|\d{2}/\d{2}/\d{4}", perto) and "tel" not in perto and "fone" not in perto: continue
        rot = re.findall(r"whats|zap|telefone|fone|tel\b|fax|celular|cel\b|ramal", limpo[max(0, m.start() - 40):m.start()].lower())
        if rot and rot[-1] in ("fax", "ramal"): continue
        out.append((n, bool(rot) and rot[-1] in ("whats", "zap")))
    return out


def junta(fones, emails, fonte, url):
    w, t = [], []
    for n, zap in fones:
        if zap or celular(n):
            if n not in w: w.append(n)
        elif n not in t: t.append(n)
    t = [n for n in t if n not in w]
    e = next((x for x in emails if not GENERICO.search(x)), "")
    if not (w or t or e): return None
    d = {"f": fonte, "u": url}
    if w: d["w"] = w[:2]
    if t: d["t"] = t[:2]
    if e: d["e"] = e
    return d


def camara():
    out = {}; H = {**UA, "accept": "application/json"}
    L = requests.get("https://dadosabertos.camara.leg.br/api/v2/deputados?itens=1000", headers=H, timeout=60).json()["dados"]
    for i, d in enumerate(L):
        time.sleep(0.25)
        try: x = requests.get(f"https://dadosabertos.camara.leg.br/api/v2/deputados/{d['id']}", headers=H, timeout=60).json()["dados"]
        except Exception as e: print("câmara", d["id"], repr(e)[:80]); continue
        st = x.get("ultimoStatus") or {}; g = st.get("gabinete") or {}
        tel = str(g.get("telefone") or "")
        fones = acha_fones(tel, "61")
        if DEBUG and i < 3: print("câmara exemplo:", d["id"], json.dumps(g, ensure_ascii=False)[:300])
        c = junta(fones, [g.get("email") or st.get("email") or ""], "Câmara dos Deputados", f"https://www.camara.leg.br/deputados/{d['id']}")
        if c: out[f"c/{d['id']}"] = c
    print("Câmara:", len(out), "de", len(L))
    return out


def senado():
    out = {}; H = {**UA, "accept": "application/json"}
    j = requests.get("https://legis.senado.leg.br/dadosabertos/senador/lista/atual", headers=H, timeout=60).json()
    L = j["ListaParlamentarEmExercicio"]["Parlamentares"]["Parlamentar"]
    for i, p in enumerate(L):
        idp = p.get("IdentificacaoParlamentar") or {}; cod = idp.get("CodigoParlamentar")
        if not cod: continue
        time.sleep(0.3)
        try: x = requests.get(f"https://legis.senado.leg.br/dadosabertos/senador/{cod}", headers=H, timeout=60).json()
        except Exception as e: print("senado", cod, repr(e)[:80]); x = {}
        tudo = json.dumps([p, x], ensure_ascii=False)
        nums = []
        for m in re.finditer(r'"NumeroTelefone"\s*:\s*"([^"]+)"', tudo):
            nums += acha_fones(m.group(1), "61")
        if DEBUG and i < 3: print("senado exemplo:", cod, re.findall(r'"(?:NumeroTelefone|EmailParlamentar|IndicadorFax)"\s*:\s*"[^"]*"', tudo)[:6])
        ems = re.findall(r'"EmailParlamentar"\s*:\s*"([^"]+)"', tudo)
        c = junta(nums, ems, "Senado Federal", f"https://www25.senado.leg.br/web/senadores/senador/-/perfil/{cod}")
        if c: out[f"s/{cod}"] = c
    print("Senado:", len(out), "de", len(L))
    return out


def bloco_contato(pg):
    """Na página de perfil, o trecho de contato do gabinete (sem o rodapé da casa, que tem os telefones gerais)."""
    rod = re.search(r"<footer[\s>]", pg, re.I)
    return pg[:rod.start()] if rod else pg


def alep():
    out = {}; S = requests.Session(); S.headers.update(UA)
    E = json.load(open(RAIZ / "est" / "PR.json")); ano = str(E.get("ano") or "22")[-2:]
    chave = {v.get("sapl", "").rstrip("/").split("/")[-1]: k for k, v in E["dep"].items()}
    t = S.get("https://www.assembleia.pr.leg.br/deputados/conheca", timeout=60).text
    # telefones que aparecem em todas as páginas (central da Assembleia) não são do gabinete
    paginas = {}
    for sl in dict.fromkeys(re.findall(r'href="https://www\.assembleia\.pr\.leg\.br/deputados/perfil/([a-z0-9-]+)"', t)):
        if sl not in chave: continue
        time.sleep(0.5)
        try: paginas[sl] = bloco_contato(S.get(f"https://www.assembleia.pr.leg.br/deputados/perfil/{sl}", timeout=60).text)
        except Exception as e: print("alep", sl, repr(e)[:80])
    comuns = contagem_comum({sl: [n for n, _ in acha_fones(p, "41")] for sl, p in paginas.items()})
    for i, (sl, p) in enumerate(paginas.items()):
        fones = [(n, z) for n, z in acha_fones(p, "41") if n not in comuns]
        ems = [m for m in re.findall(r'href="mailto:\s*([^"?\s]+)', p, re.I) if EMAIL.fullmatch(m) and "ouvidoria" not in m.lower()]
        if DEBUG and i < 3: print("alep exemplo:", sl, fones[:4], len(ems))
        c = junta(fones, ems, "Assembleia Legislativa do Paraná", f"https://www.assembleia.pr.leg.br/deputados/perfil/{sl}")
        if c: out[f"e/PR/{ano}/{chave[sl]}"] = c
    print("ALEP:", len(out), "de", len(paginas), "· números comuns ignorados:", len(comuns))
    return out


def contagem_comum(por_pagina):
    from collections import Counter
    cnt = Counter(n for L in por_pagina.values() for n in set(L))
    lim = max(3, len(por_pagina) // 3)
    return {n for n, k in cnt.items() if k >= lim}


def norm_num(v, ddd_padrao):
    """Um número escrito de qualquer jeito ("(41) 9 8736-2822", "41987362822", "3350-4711") vira 55 + DDD + número, ou None."""
    d = re.sub(r"\D", "", str(v or ""))
    if d.startswith("55") and len(d) in (12, 13): d = d[2:]
    if d.startswith("0"): d = d.lstrip("0")
    if len(d) in (8, 9): d = ddd_padrao + d
    if len(d) == 10 and d[2] in "6789": d = d[:2] + "9" + d[2:]   # celular escrito sem o 9 da frente
    if len(d) not in (10, 11) or d[0] == "0" or d[2] in "01" or (len(d) == 11 and d[2] != "9"): return None
    return "55" + d


def valores(x):
    """Os números escritos num campo (texto, HTML, lista ou {"data": "<p>3350-4711 (4712 a 4716)</p>"}), um por item."""
    if isinstance(x, (list, tuple)): return [v for y in x for v in valores(y)]
    if isinstance(x, dict): return valores(x.get("data") if "data" in x else list(x.values()))
    if x in (None, "", False): return []
    t = re.sub(r"\([^)]*\ba\b[^)]*\)", " ", re.sub(r"<[^>]+>", " ", html.unescape(str(x))))   # tira "(4712 a 4716)" (ramais)
    return re.findall(r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?9?\s?\d{4}[\s.-]?\d{4}", t)


def cmc():
    out = {}
    t = saida_br.get("https://www.cmc.pr.gov.br/vereadores/conheca-os-vereadores", headers={**UA, "accept": "text/html"}, timeout=90).text
    X = json.load(open(RAIZ / "cam" / "75353.json"))["dep"]
    chave = {v.get("sapl", "").rstrip("/").split("/")[-1]: k for k, v in X.items()}
    n = 0
    for sl in dict.fromkeys(re.findall(r'/vereadores/([a-z0-9-]+)"', t)):
        if sl not in chave: continue
        time.sleep(0.4)
        r = saida_br.get(f"https://www.cmc.pr.gov.br/++api++/vereadores/{sl}", headers={**UA, "accept": "application/json"}, timeout=90)
        j = r.json() if r is not None and r.ok else {}
        if not j or j.get("ex_vereador"): continue
        # campos próprios da página do vereador: "whatsapp", "telefone_principal" e "telefones"
        zap = [norm_num(v, "41") for v in valores(j.get("whatsapp"))]
        tel = [norm_num(v, "41") for v in valores(j.get("telefone_principal")) + valores(j.get("telefones"))]
        fones = [(x, True) for x in zap if x] + [(x, False) for x in tel if x]
        em = j.get("email_contato") or ""
        ems = [em] if isinstance(em, str) and EMAIL.fullmatch(em.strip()) else [e for e in dict.fromkeys(EMAIL.findall(json.dumps(j, ensure_ascii=False))) if "cmc.pr.gov.br" in e]
        if DEBUG and n < 4: print("cmc exemplo:", sl, "whatsapp=", json.dumps(j.get("whatsapp"), ensure_ascii=False)[:80], "tel=", json.dumps(j.get("telefones"), ensure_ascii=False)[:120], "->", fones[:3]); n += 1
        c = junta(fones, [e.strip() for e in ems], "Câmara Municipal de Curitiba", f"https://www.cmc.pr.gov.br/vereadores/{sl}")
        if c: out[f"m/PR/75353/{chave[sl]}"] = c
    print("CMC:", len(out), "vereadores com contato ·", sum(1 for v in out.values() if v.get("w")), "com WhatsApp")
    return out


def main():
    marca = RAIZ / "_contatos.txt"
    if os.environ.get("FORCA") != "1" and not os.environ.get("PADROES_IN") and marca.exists():
        try:
            dias = (time.time() - time.mktime(time.strptime(marca.read_text().strip(), "%Y-%m-%d"))) / 86400
            if dias < 7: print(f"Contatos coletados há {int(dias)} dia(s): fica para depois."); return
        except Exception: pass
    velho = (json.load(open(SAIDA)).get("p") or {}) if SAIDA.exists() else {}
    novo = {}
    so = (re.search(r"so=(\w+)", os.environ.get("PADROES_IN", "")) or [None, ""])[1]
    for nome, f in (("camara", camara), ("senado", senado), ("alep", alep), ("cmc", cmc)):
        if so and nome != so: continue
        try:
            r = f()
            if not r: raise RuntimeError("nenhum contato")
            novo.update(r)
        except Exception as e:
            print("falhou", nome, repr(e)[:200], "· mantém os contatos anteriores dessa casa")
            pref = {"camara": "c/", "senado": "s/", "alep": "e/PR/", "cmc": "m/PR/75353/"}[nome]
            novo.update({k: v for k, v in velho.items() if k.startswith(pref)})
    w = sum(1 for v in novo.values() if v.get("w")); t = sum(1 for v in novo.values() if v.get("t")); e = sum(1 for v in novo.values() if v.get("e"))
    print(f"Total: {len(novo)} políticos com contato · WhatsApp {w} · telefone {t} · e-mail {e}")
    if os.environ.get("SO_TESTE") == "1": return
    json.dump({"gerado": time.strftime("%Y-%m-%d"), "p": novo}, open(SAIDA, "w"), ensure_ascii=False, separators=(",", ":"))
    (RAIZ / "_contatos.txt").write_text(time.strftime("%Y-%m-%d"))


if __name__ == "__main__":
    main()
