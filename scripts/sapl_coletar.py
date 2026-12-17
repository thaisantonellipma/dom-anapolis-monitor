"""Coleta incremental do SAPL da Câmara de Anápolis (API pública).

Guarda matérias (requerimentos, indicações, projetos...) com autor, e as sessões
plenárias com links de pauta, ata e vídeo. Mostra o que é novo desde a última execução.

Uso: python scripts/sapl_coletar.py [ANO_INICIAL]   (padrão: ano corrente)
"""
import datetime, json, os, sys, time, urllib.request

BASE = "https://sapl.anapolis.go.leg.br"
UA = {"User-Agent": "Mozilla/5.0 (monitor-camara-anapolis)"}
PASTA = "dados/sapl"
ARQ_MAT = f"{PASTA}/materias.jsonl"
ARQ_SES = f"{PASTA}/sessoes.json"
ARQ_NOVOS = f"{PASTA}/novos_ultima_execucao.json"


def get(url, tentativas=4):
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except Exception:
            if i == tentativas - 1:
                raise
            time.sleep(3 * (i + 1))


def paginas(caminho, **filtros):
    """Percorre todas as páginas de um endpoint da API."""
    pagina = 1
    while True:
        q = "&".join(f"{k}={v}" for k, v in {**filtros, "page_size": 100, "page": pagina, "format": "json"}.items())
        r = get(f"{BASE}/api/{caminho}/?{q}")
        yield from r["results"]
        if not r["pagination"].get("next_page"):
            return
        pagina = r["pagination"]["next_page"]
        time.sleep(0.2)


def ler_jsonl(arq):
    if not os.path.exists(arq):
        return {}
    with open(arq, encoding="utf-8") as f:
        return {m["id"]: m for m in map(json.loads, f) if m}


def main(ano_ini):
    os.makedirs(PASTA, exist_ok=True)
    hoje = datetime.date.today()
    tipos = {t["id"]: t["sigla"] for t in paginas("materia/tipomaterialegislativa")}
    autores = {}

    def autor(aid):
        if aid not in autores:
            autores[aid] = get(f"{BASE}/api/base/autor/{aid}/?format=json").get("nome", f"autor {aid}")
            time.sleep(0.1)
        return autores[aid]

    antigas = ler_jsonl(ARQ_MAT)
    novas, alteradas = [], []
    for ano in range(ano_ini, hoje.year + 1):
        for m in paginas("materia/materialegislativa", ano=ano):
            reg = {
                "id": m["id"], "titulo": m["__str__"], "tipo": tipos.get(m["tipo"], str(m["tipo"])),
                "ano": m["ano"], "numero": m["numero"], "data": m["data_apresentacao"],
                "ementa": (m.get("ementa") or "").strip(), "em_tramitacao": m.get("em_tramitacao"),
                "resultado": m.get("resultado") or "", "prazo": m.get("data_fim_prazo"),
                "atualizada_em": m.get("data_ultima_atualizacao"),
                "autores": [autor(a) for a in m.get("autores", [])],
                "url": f"{BASE}/materia/{m['id']}",
            }
            ant = antigas.get(m["id"])
            if ant is None:
                novas.append(reg)
            elif ant.get("atualizada_em") != reg["atualizada_em"] or ant.get("resultado") != reg["resultado"]:
                alteradas.append(reg)
            antigas[m["id"]] = reg

    with open(ARQ_MAT, "w", encoding="utf-8") as f:
        for m in sorted(antigas.values(), key=lambda x: (x["data"] or "", x["id"])):
            f.write(json.dumps(m, ensure_ascii=False) + "\n")

    sessoes = {}
    if os.path.exists(ARQ_SES):
        sessoes = {s["id"]: s for s in json.load(open(ARQ_SES, encoding="utf-8"))}
    ses_novas = []
    for ano in range(ano_ini, hoje.year + 1):
        for s in paginas("sessao/sessaoplenaria", data_inicio__year=ano):
            reg = {
                "id": s["id"], "sessao": s["__str__"], "data": s["data_inicio"],
                "video": s.get("url_video") or "", "pauta": s.get("upload_pauta") or "",
                "ata": s.get("upload_ata") or "",
            }
            if s["id"] not in sessoes:
                ses_novas.append(reg)
            sessoes[s["id"]] = reg
    with open(ARQ_SES, "w", encoding="utf-8") as f:
        json.dump(sorted(sessoes.values(), key=lambda s: (s["data"] or "", s["id"])), f, ensure_ascii=False, indent=1)

    with open(ARQ_NOVOS, "w", encoding="utf-8") as f:
        json.dump({"executado_em": datetime.datetime.utcnow().isoformat() + "Z", "materias_novas": novas,
                   "materias_alteradas": alteradas, "sessoes_novas": ses_novas}, f, ensure_ascii=False, indent=1)
    print(f"matérias: {len(antigas)} no total, {len(novas)} novas, {len(alteradas)} alteradas; "
          f"sessões: {len(sessoes)} no total, {len(ses_novas)} novas")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else datetime.date.today().year)
