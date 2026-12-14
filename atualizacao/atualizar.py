"""Atualização semanal da legislação federal.

Fontes: lista de normas do Senado (dados abertos), relações "altera" do normas.leg.br
e o texto compilado do Planalto (convertido por planalto2md.py).

Uso:
    python3 -I atualizacao/atualizar.py --github GabrielBleite/leis [--anos 2026,2027] [--simular]
        sem clone: lê pela API do GitHub só os índices, o estado e as normas alteradas, e publica
        tudo num único commit direto no ramo (--ramo, padrão main). Precisa do `gh` autenticado.
    python3 -I atualizacao/atualizar.py [--anos ...] [--simular]
        na raiz de um clone: lê e grava no disco; o commit fica com quem chama.
    python3 -I atualizacao/atualizar.py --git [--ramo main]
        num clone parcial SEM checkout do acervo (a rotina da nuvem): lê os objetos do git e publica
        com `git push`, montando o commit sem índice. Use onde o proxy bloqueia a API de escrita.

O que faz:
1. normas NOVAS: tudo o que o Senado lista no(s) ano(s) e ainda não tem arquivo;
2. normas ALTERADAS: as que cada norma nova altera (normas.leg.br) entram em
   atualizacao/estado.json e são rebaixadas do Planalto por até 5 semanas, porque o
   Planalto leva dias para compilar a alteração; só é gravada se o texto mudou e
   passou nas conferências;
3. atualiza as linhas dos índices (indices/federal/<pasta>/<ano>.tsv e indices/federal.tsv);
4. escreve atualizacao/relatorios/AAAA-MM-DD.md e imprime um resumo JSON na última linha.
No modo --github faz o commit; no modo disco, quem chama decide.
"""
import argparse, collections, datetime as dt, json, os, re, subprocess, sys, tempfile, time, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import planalto2md as p2m  # noqa: E402
import gerar_indices as gi  # noqa: E402
from acervo import Disco, Git, GitHub  # noqa: E402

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


def ler_fm(t):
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


_INDICES = {}


def arquivos(ac, pasta):
    """Linhas do índice de uma pasta (ex.: federal/leis-ordinarias/2026), por nome de arquivo."""
    if pasta not in _INDICES:
        t = ac.ler(f"indices/{pasta}.tsv")
        _INDICES[pasta] = {ln.split("\t", 1)[0]: ln for ln in (t.splitlines()[1:] if t else []) if ln}
    return _INDICES[pasta]


def achar(ac, pasta, ano, pref, n):
    nomes = sorted(x for x in arquivos(ac, f"federal/{pasta}/{ano}") if x.startswith(f"{pref}-{n}-"))
    return f"federal/{pasta}/{ano}/{nomes[0]}" if nomes else None


def atualizar_indices(ac, gravados):
    """Regrava só as linhas das normas gravadas e a contagem por pasta em indices/federal.tsv."""
    por_pasta = collections.defaultdict(dict)
    for caminho, md in gravados.items():
        if caminho.startswith("federal/"):
            pasta, nome = caminho.rsplit("/", 1)
            por_pasta[pasta][nome] = md
    if not por_pasta:
        return
    for pasta, arqs in por_pasta.items():
        linhas = arquivos(ac, pasta)
        for nome, md in arqs.items():
            fm, _ = ler_fm(md)
            ementa = gi.limpa(fm.get("ementa", ""))
            if len(ementa) > 300:
                ementa = ementa[:297] + "..."
            linhas[nome] = "\t".join([nome, gi.limpa(fm.get("numero", "")), gi.limpa(fm.get("data", "")),
                                      gi.limpa(fm.get("titulo", "")), ementa])
        ordem = sorted(linhas, key=gi.chave_ordem)
        ac.gravar(f"indices/{pasta}.tsv", "\n".join(["arquivo\tnumero\tdata\ttitulo\tementa"]
                                                    + [linhas[k] for k in ordem]) + "\n")
    t = ac.ler("indices/federal.tsv") or ""
    cont = {}
    for ln in t.splitlines()[1:]:
        if ln:
            p, q, _ = ln.split("\t")
            cont[p] = int(q)
    for pasta in por_pasta:
        cont[pasta] = len(arquivos(ac, pasta))
    ac.gravar("indices/federal.tsv", "\n".join(["pasta\tquantidade\tindice"]
                                               + [f"{p}\t{cont[p]}\tindices/{p}.tsv" for p in sorted(cont)]) + "\n")


def caminho_por_urn(urn, ac):
    m = re.match(r"urn:lex:br:federal:([\w.]+):(\d{4})-(\d\d)-(\d\d);(\d+)", urn)
    if not m:
        return None, None
    tipo_urn, ano, mes, dia, n = m.groups()
    if tipo_urn == "constituicao":
        return "constituicao.md", ("constituicao", n, "1988")
    if tipo_urn not in URN_PASTA:
        return None, None
    pasta, pref = URN_PASTA[tipo_urn][:2]
    return achar(ac, pasta, ano, pref, n), (tipo_urn, n, ano)


def main():
    ap = argparse.ArgumentParser()
    hoje = dt.date.today()
    padrao = [hoje.year - 1, hoje.year] if hoje.timetuple().tm_yday <= 45 else [hoje.year]
    ap.add_argument("--anos", default=",".join(map(str, padrao)))
    ap.add_argument("--simular", action="store_true", help="não grava nada")
    ap.add_argument("--github", metavar="DONO/REPO", help="trabalha direto no GitHub, sem clone")
    ap.add_argument("--git", action="store_true", help="clone parcial sem checkout; publica com git push")
    ap.add_argument("--ramo", default="main", help="ramo onde publicar nos modos --github e --git")
    a = ap.parse_args()
    anos = [int(x) for x in a.anos.split(",")]
    if a.github:
        ac = GitHub(a.github, a.ramo)
    elif a.git:
        ac = Git(".", ramo=a.ramo)
        url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout
        m = re.search(r"github\.com[/:]([^/]+/[^/.\s]+)", url)
        a.github_link = m.group(1) if m else None
    else:
        if not os.path.isdir("federal") or not os.path.exists("constituicao.md"):
            sys.exit("rode na raiz do repositório (com federal/ no disco) ou use --github DONO/REPO")
        ac = Disco()

    estado_txt = ac.ler("atualizacao/estado.json")
    estado = json.loads(estado_txt) if estado_txt else {"pendentes": {}}
    gravados = {}
    rel = {"novas": [], "novas_sem_texto": [], "alteradas": [], "alteradas_sem_mudanca": [],
           "rejeitadas": [], "nao_encontradas": []}
    tmp = tempfile.mkdtemp(prefix="leis-")

    # 1. normas novas
    for ano in anos:
        for t, (pasta, pref, nome, tipo, turn) in TIPOS.items():
            for d in lista_senado(t, ano):
                n = d.get("numero", "")
                if not n.isdigit() or not d.get("dataassinatura"):
                    continue
                data = "-".join(reversed(d["dataassinatura"].split("/")))
                if achar(ac, pasta, ano, pref, n):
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
                md = p2m.frontmatter(titulo, tipo, n, data, (d.get("ementa") or "").strip(), urn, url) + corpo
                if not a.simular:
                    ac.gravar(destino, md)
                gravados[destino] = md
                rel["novas"].append(f"{titulo}: {na} artigos ({destino})")
                if t != "DEC":
                    for alvo in alteradas_por(turn, data, n):
                        estado["pendentes"].setdefault(alvo, {"desde": hoje.isoformat(), "por": titulo})

    # 2. normas alteradas (pendentes, inclusive de semanas anteriores)
    for urn, info in sorted(estado["pendentes"].items()):
        idade = (hoje - dt.date.fromisoformat(info["desde"])).days
        caminho, chave = caminho_por_urn(urn, ac)
        if not caminho:
            rel["nao_encontradas"].append(f"{urn} (alterada por {info['por']})")
            estado["pendentes"].pop(urn)
            continue
        texto_antigo = ac.ler(caminho)
        if texto_antigo is None:
            rel["nao_encontradas"].append(f"{urn} (índice aponta {caminho}, mas o arquivo não existe)")
            estado["pendentes"].pop(urn)
            continue
        fm, corpo_antigo = ler_fm(texto_antigo)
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
                md = p2m.frontmatter(titulo, fm.get("tipo", ""), fm.get("numero", ""), fm.get("data", ""),
                                     fm.get("ementa", ""), fm.get("urn", urn), url) + corpo
                if not a.simular:
                    ac.gravar(caminho, md)
                gravados[caminho] = md
                rel["alteradas"].append(f"{titulo}: {antigo}→{na} artigos (por {info['por']})")
        else:
            rel["alteradas_sem_mudanca"].append(f"{fm.get('titulo') or caminho} (Planalto sem página; tentar de novo)")
        if idade >= 7 * SEMANAS_PENDENTE:
            estado["pendentes"].pop(urn)

    # 3. índices e estado
    if not a.simular:
        atualizar_indices(ac, gravados)
        ac.gravar("atualizacao/estado.json", json.dumps(estado, ensure_ascii=False, indent=1, sort_keys=True))
        linhas = [f"# Atualização de {hoje.isoformat()}", ""]
        for k, titulo in [("novas", "Normas novas"), ("alteradas", "Normas alteradas (texto regravado)"),
                          ("rejeitadas", "Rejeitadas pelas conferências (precisam de olho humano)"),
                          ("novas_sem_texto", "Novas sem texto no Planalto (tentar de novo)"),
                          ("alteradas_sem_mudanca", "Alteradas ainda sem mudança no Planalto"),
                          ("nao_encontradas", "Alteradas que não existem no acervo")]:
            linhas += [f"## {titulo} ({len(rel[k])})", ""] + [f"- {x}" for x in rel[k]] + [""]
        rel_p = f"atualizacao/relatorios/{hoje.isoformat()}.md"
        anterior = ac.ler(rel_p)  # segunda execução no mesmo dia: acrescenta em vez de apagar
        texto = "\n".join(linhas)
        if anterior:
            texto = anterior.rstrip("\n") + "\n\n---\n\n" + texto.replace(
                f"# Atualização de {hoje.isoformat()}", f"# Nova execução em {hoje.isoformat()}", 1)
        ac.gravar(rel_p, texto)
    commit = None
    if not a.simular and (rel["novas"] or rel["alteradas"] or a.github or a.git):
        commit = ac.publicar(f"atualiza legislação federal ({hoje.isoformat()})")
    resumo = {k: len(v) for k, v in rel.items()} | {"pendentes": len(estado["pendentes"])}
    if commit:
        repo = a.github or getattr(a, "github_link", None)
        resumo["commit"] = f"https://github.com/{repo}/commit/{commit}" if repo else commit
    print(json.dumps(resumo, ensure_ascii=False))


if __name__ == "__main__":
    main()
