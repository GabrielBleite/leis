"""Atualização semanal da legislação federal.

Fontes: lista de normas do Senado (dados abertos), relações "altera" do normas.leg.br
e o texto compilado do Planalto (convertido por planalto2md.py).

Uso, na raiz do repositório (com federal/ e constituicao.md no disco):
    python3 -I atualizacao/atualizar.py [--anos 2026,2027] [--simular]

O que faz:
1. normas NOVAS: tudo o que o Senado lista no(s) ano(s) e ainda não tem arquivo;
2. normas ALTERADAS: as que cada norma nova altera (normas.leg.br) entram em
   atualizacao/estado.json e são rebaixadas do Planalto por até 5 semanas, porque o
   Planalto leva dias para compilar a alteração; só é gravada se o texto mudou e
   passou nas conferências;
3. regenera os índices das pastas tocadas (gerar_indices.py);
4. escreve atualizacao/relatorios/AAAA-MM-DD.md e imprime um resumo JSON na última linha.
Não faz commit: quem chama decide.
"""
import argparse, datetime as dt, glob, json, os, re, subprocess, sys, tempfile, time, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import planalto2md as p2m  # noqa: E402
import gerar_indices  # noqa: E402

UA = "Mozilla/5.0 (atualizacao-leis; +https://github.com/GabrielBleite/leis)"
P = "https://www.planalto.gov.br/ccivil_03/"
SEMANAS_PENDENTE = 5
TIPOS = {  # Senado -> (pasta, prefixo, nome, tipo, tipo na URN)
    "LEI": ("leis-ordinarias", "lei", "Lei", "Lei Ordinária", "lei"),
    "LCP": ("leis-complementares", "lcp", "Lei Complementar", "Lei Complementar", "lei.complementar"),
    "EMC": ("emendas-constitucionais", "emc", "Emenda Constitucional", "Emenda Constitucional", "emenda.constitucional"),
    "MPV": ("medidas-provisorias", "mpv", "Medida Provisória", "Medida Provisória", "medida.provisoria"),
    "DEC": ("decretos", "dec", "Decreto", "Decreto", "decreto"),
}
URN_PASTA = {"lei": ("leis-ordinarias", "lei", "Lei", "Lei Ordinária"),
             "lei.complementar": ("leis-complementares", "lcp", "Lei Complementar", "Lei Complementar"),
             "decreto.lei": ("decretos-lei", "del", "Decreto-Lei", "Decreto-Lei"),
             "decreto": ("decretos", "dec", "Decreto", "Decreto"),
             "medida.provisoria": ("medidas-provisorias", "mpv", "Medida Provisória", "Medida Provisória")}


def get_json(url):
    for tentativa in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            return json.load(urllib.request.urlopen(req, timeout=120))
        except Exception:
            if tentativa == 2:
                raise
            time.sleep(5)


def baixar(url, destino):
    """curl: o Planalto derruba conexões do urllib. Devolve True se veio uma norma de verdade."""
    r = subprocess.run(["curl", "-sSL", "--retry", "3", "--retry-delay", "5", "--max-time", "180",
                        "-A", UA, "-o", destino, "-w", "%{http_code}", url], capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != "200" or not os.path.exists(destino):
        return False
    texto = p2m.decodificar(open(destino, "rb").read())
    return len(texto) > 2000 and re.search(r"Art\.?(\s|&nbsp;)*1", texto) is not None


def faixa(ano):
    ano = int(ano)
    # o Planalto agrupa por mandato: _ato2004-2006 é a exceção; depois, blocos de 4 anos
    blocos = [(2004, 2006), (2007, 2010), (2011, 2014), (2015, 2018), (2019, 2022), (2023, 2026)]
    blocos += [(2027 + 4 * i, 2030 + 4 * i) for i in range(10)]
    for a, b in blocos:
        if a <= ano <= b:
            return f"_ato{a}-{b}/{ano}/"
    return None


def urls_planalto(tipo_urn, n, ano, compilado):
    f = faixa(ano)
    if tipo_urn == "lei":
        pref = f"{f}lei/" if f else ("leis/" if int(ano) < 2000 else f"leis/{ano}/")
        nomes = [f"l{n}compilado.htm", f"l{n}compilada.htm", f"l{n}.htm"] if compilado else [f"l{n}.htm"]
        return [P + pref + x for x in nomes]
    if tipo_urn == "lei.complementar":
        nomes = [f"lcp{n}compilado.htm", f"Lcp{n}compilado.htm", f"lcp{n}.htm", f"Lcp{n}.htm"]
        return [P + "leis/lcp/" + x for x in (nomes if compilado else nomes[2:])]
    if tipo_urn == "emenda.constitucional":
        return [P + f"constituicao/emendas/emc/emc{n}.htm"]
    if tipo_urn == "medida.provisoria":
        return [P + f"{f}mpv/mpv{n}.htm", P + f"{f}Mpv/mpv{n}.htm"] if f else []
    if tipo_urn == "decreto":
        if not f:
            return [P + f"decreto/{ano}/d{n}.htm", P + f"decreto/d{n}.htm", P + f"decreto/D{n}.htm"]
        return [P + f"{f}decreto/d{n}.htm", P + f"{f}decreto/D{n}.htm"]
    if tipo_urn == "decreto.lei":
        return [P + f"decreto-lei/del{n}compilado.htm", P + f"decreto-lei/del{n}.htm", P + f"Decreto-Lei/Del{n}.htm"]
    return []


def baixar_primeira(urls, tmp):
    for i, u in enumerate(urls):
        destino = os.path.join(tmp, f"p{abs(hash(u))}.htm")
        if baixar(u, destino):
            return u, open(destino, "rb").read()
        time.sleep(1)
    return None, None


def lista_senado(tipo, ano):
    try:
        j = get_json(f"https://legis.senado.leg.br/dadosabertos/legislacao/lista.json?tipo={tipo}&ano={ano}")
        d = j["ListaDocumento"]["documentos"]["documento"]
    except Exception as e:
        print(f"aviso: lista do Senado {tipo}/{ano} falhou: {e}", file=sys.stderr)
        return []
    return d if isinstance(d, list) else [d]


def alteradas_por(tipo_urn, data, n):
    try:
        m = get_json(f"https://normas.leg.br/api/public/normas?urn=urn:lex:br:federal:{tipo_urn}:{data};{n}"
                     "&tipo_documento=maior-detalhe")
    except Exception as e:
        print(f"aviso: normas.leg.br {tipo_urn} {n}: {e}", file=sys.stderr)
        return []
    urns = set()
    for a in m.get("legislationAmends") or []:
        u = a if isinstance(a, str) else (a.get("@id") or "")
        mm = re.search(r"urn=(urn:lex:[^!&]+)", u)
        if mm:
            urns.add(mm.group(1))
    return sorted(urns)


def ler_fm(caminho):
    t = open(caminho, encoding="utf-8").read()
    if not t.startswith("---\n"):
        return {}, t
    fm, corpo = t[4:].split("\n---\n", 1)
    campos = {}
    for ln in fm.split("\n"):
        k, _, v = ln.partition(": ")
        v = v.strip()
        if v.startswith('"'):
            try:
                v = json.loads(v)
            except ValueError:
                pass
        campos[k] = v
    return campos, corpo


def n_artigos(corpo):
    return len(re.findall(r"^\*\*Art\.", corpo, re.M))


def caminho_por_urn(urn):
    m = re.match(r"urn:lex:br:federal:([\w.]+):(\d{4})-(\d\d)-(\d\d);(\d+)", urn)
    if not m:
        return None, None
    tipo_urn, ano, mes, dia, n = m.groups()
    if tipo_urn == "constituicao":
        return "constituicao.md", ("constituicao", n, "1988")
    if tipo_urn not in URN_PASTA:
        return None, None
    pasta, pref = URN_PASTA[tipo_urn][:2]
    achados = sorted(glob.glob(f"federal/{pasta}/{ano}/{pref}-{n}-*.md"))
    return (achados[0] if achados else None), (tipo_urn, n, ano)


def main():
    ap = argparse.ArgumentParser()
    hoje = dt.date.today()
    padrao = [hoje.year - 1, hoje.year] if hoje.timetuple().tm_yday <= 45 else [hoje.year]
    ap.add_argument("--anos", default=",".join(map(str, padrao)))
    ap.add_argument("--simular", action="store_true", help="não grava nada")
    a = ap.parse_args()
    anos = [int(x) for x in a.anos.split(",")]
    if not os.path.isdir("federal") or not os.path.exists("constituicao.md"):
        sys.exit("rode na raiz do repositório, com federal/ e constituicao.md no disco")

    estado_p = os.path.join(AQUI, "estado.json")
    estado = json.load(open(estado_p, encoding="utf-8")) if os.path.exists(estado_p) else {"pendentes": {}}
    rel = {"novas": [], "novas_sem_texto": [], "alteradas": [], "alteradas_sem_mudanca": [],
           "rejeitadas": [], "nao_encontradas": []}
    tocadas = set()
    tmp = tempfile.mkdtemp(prefix="leis-")

    # 1. normas novas
    for ano in anos:
        for t, (pasta, pref, nome, tipo, turn) in TIPOS.items():
            for d in lista_senado(t, ano):
                n = d.get("numero", "")
                if not n.isdigit() or not d.get("dataassinatura"):
                    continue
                data = "-".join(reversed(d["dataassinatura"].split("/")))
                if glob.glob(f"federal/{pasta}/{ano}/{pref}-{n}-*.md"):
                    continue
                destino = f"federal/{pasta}/{ano}/{pref}-{n}-{data}.md"
                num_fmt = f"{int(n):,}".replace(",", ".") if t in ("LEI", "DEC", "MPV") else n
                titulo = f"{nome} nº {num_fmt} de {data[8:]}/{data[5:7]}/{data[:4]}"
                url, raw = baixar_primeira(urls_planalto(turn, n, ano, compilado=True), tmp)
                if not raw:
                    rel["novas_sem_texto"].append(f"{titulo} (Planalto ainda sem a página)")
                    continue
                corpo, na = p2m.converter(raw, titulo)
                urn = f"urn:lex:br:federal:{turn}:{data};{n}"
                if not a.simular:
                    os.makedirs(os.path.dirname(destino), exist_ok=True)
                    md = p2m.frontmatter(titulo, tipo, n, data, (d.get("ementa") or "").strip(), urn, url) + corpo
                    open(destino, "w", encoding="utf-8", newline="\n").write(md)
                tocadas.add(os.path.dirname(destino))
                rel["novas"].append(f"{titulo}: {na} artigos ({destino})")
                if t != "DEC":
                    for alvo in alteradas_por(turn, data, n):
                        estado["pendentes"].setdefault(alvo, {"desde": hoje.isoformat(), "por": titulo})

    # 2. normas alteradas (pendentes, inclusive de semanas anteriores)
    for urn, info in sorted(estado["pendentes"].items()):
        idade = (hoje - dt.date.fromisoformat(info["desde"])).days
        caminho, chave = caminho_por_urn(urn)
        if not caminho:
            rel["nao_encontradas"].append(f"{urn} (alterada por {info['por']})")
            estado["pendentes"].pop(urn)
            continue
        fm, corpo_antigo = ler_fm(caminho)
        if chave[0] == "constituicao":
            urls = [P + "constituicao/constituicaocompilado.htm"]
        else:
            urls = urls_planalto(chave[0], chave[1], chave[2], compilado=True)
        url, raw = baixar_primeira(urls, tmp)
        if raw:
            titulo = fm.get("titulo") or caminho
            corpo, na = p2m.converter(raw, titulo)
            antigo = n_artigos(corpo_antigo)
            if corpo.strip() == corpo_antigo.strip():
                rel["alteradas_sem_mudanca"].append(f"{titulo} (aguardando o Planalto compilar)")
            elif antigo and (na < 0.7 * antigo or len(corpo) < 0.5 * len(corpo_antigo)):
                rel["rejeitadas"].append(f"{titulo}: {antigo}→{na} artigos, {len(corpo_antigo)}→{len(corpo)} "
                                         "caracteres; mantida a versão anterior")
            else:
                if not a.simular:
                    md = p2m.frontmatter(titulo, fm.get("tipo", ""), fm.get("numero", ""), fm.get("data", ""),
                                         fm.get("ementa", ""), fm.get("urn", urn), url) + corpo
                    open(caminho, "w", encoding="utf-8", newline="\n").write(md)
                tocadas.add(os.path.dirname(caminho) or ".")
                rel["alteradas"].append(f"{titulo}: {antigo}→{na} artigos (por {info['por']})")
        if idade >= 7 * SEMANAS_PENDENTE:
            estado["pendentes"].pop(urn)

    # 3. índices e estado
    if not a.simular:
        gerar_indices.atualizar_federal(sorted(p for p in tocadas if p.startswith("federal/")))
        json.dump(estado, open(estado_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
        os.makedirs(os.path.join(AQUI, "relatorios"), exist_ok=True)
        linhas = [f"# Atualização de {hoje.isoformat()}", ""]
        for k, titulo in [("novas", "Normas novas"), ("alteradas", "Normas alteradas (texto regravado)"),
                          ("rejeitadas", "Rejeitadas pelas conferências (precisam de olho humano)"),
                          ("novas_sem_texto", "Novas sem texto no Planalto (tentar de novo)"),
                          ("alteradas_sem_mudanca", "Alteradas ainda sem mudança no Planalto"),
                          ("nao_encontradas", "Alteradas que não existem no acervo")]:
            linhas += [f"## {titulo} ({len(rel[k])})", ""] + [f"- {x}" for x in rel[k]] + [""]
        open(os.path.join(AQUI, "relatorios", f"{hoje.isoformat()}.md"), "w", encoding="utf-8",
             newline="\n").write("\n".join(linhas))
    print(json.dumps({k: len(v) for k, v in rel.items()} | {"pendentes": len(estado["pendentes"])},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
