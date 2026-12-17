/* Conta cada abertura de página (inclusive F5) e mantém o "no site agora" (quem abriu nos últimos 5 minutos).
   Fala direto com o Supabase (sem a biblioteca de 200 KB do CDN, que às vezes não carregava no celular e deixava o contador vazio).
   Uso: <script src="contador.js"></script> depois de config.js. */
(function () {
  const C = window.FB_CFG || {};
  let sess = null;
  try { sess = sessionStorage.getItem("fb_sess"); if (!sess) { sess = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now()).replace(/-/g, ""); sessionStorage.setItem("fb_sess", sess); } } catch (e) { sess = String(Date.now()) + "x" + String(Math.random()).slice(2, 10); }
  const ouvintes = [];
  const avisa = (d) => ouvintes.forEach((f) => { try { f(d); } catch (e) {} });
  let contou = false;
  const chama = async (conta, tentativa) => {
    try {
      /* 1º pelo próprio site (/api/acesso); se falhar, direto no Supabase */
      let r = null;
      try { r = await fetch("/api/acesso", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ s: sess, c: conta }), cache: "no-store" }); } catch (e) {}
      if ((!r || !r.ok) && C.url && C.key) r = await fetch(C.url + "/rest/v1/rpc/registrar_acesso", { method: "POST", headers: { apikey: C.key, "Content-Type": "application/json" }, body: JSON.stringify({ p_sessao: sess, p_conta: conta }) });
      if (r.ok) { const d = await r.json(); if (d && typeof d.total !== "undefined") { if (conta) contou = true; window.FB_ACESSOS = d; avisa(d); return d; } }
    } catch (e) {}
    tentativa = (tentativa || 0) + 1;
    if (tentativa < 4) setTimeout(() => chama(conta, tentativa), 1500 * tentativa); /* rede do celular oscila: tenta de novo em 1,5 s, 3 s e 4,5 s */
    return null;
  };
  chama(true);
  setInterval(() => { if (!document.hidden) chama(!contou); }, 60000);
  window.FBContador = { ouvir: (f) => { ouvintes.push(f); if (window.FB_ACESSOS) f(window.FB_ACESSOS); } };
})();
