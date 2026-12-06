"""Gera os índices em indices/: um TSV por pasta de normas e um TSV por área listando as pastas.

    indices/<area>.tsv                      pasta, quantidade, índice
    indices/<pasta da norma>.tsv            federal: arquivo, número, data, título, ementa
                                            demais áreas: arquivo (o nome já traz tipo, número e ano)

Uso, na raiz do repositório:
    python3 -I atualizacao/gerar_indices.py --tudo      # tudo; caminhos das áreas não federais vêm do git
    (atualizar.py chama atualizar_federal() só para as pastas que mudaram)
Arquivos e pastas que começam com "_" (auditorias e insumos do projeto original) ficam de fora.
"""
import collections, json, os, re, subprocess, sys

AREAS = ["federal", "estaduais", "municipais", "reguladores", "jurisprudencia", "tratados"]


def limpa(v):
    return re.sub(r"\s+", " ", str(v)).strip()


def campos(caminho):
    with open(caminho, encoding="utf-8", errors="replace") as f:
        t = f.read(8192)
    out = {}
    if t.startswith("---\n"):
        for ln in t[4:].split("\n---", 1)[0].split("\n"):
            k, _, v = ln.partition(": ")
            v = v.strip()
            if v.startswith('"'):
                try:
                    v = json.loads(v)
                except ValueError:
                    v = v.strip('"')
            out[k] = v
    return out


def chave_ordem(nome):
    m = re.search(r"-(\d+)-", nome)
    return (int(m.group(1)) if m else 10**12, nome)


def escrever(caminho, linhas):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linhas) + "\n")


def indice_federal(pasta):
    nomes = sorted((n for n in os.listdir(pasta) if n.endswith(".md") and not n.startswith("_")), key=chave_ordem)
    linhas = ["arquivo\tnumero\tdata\ttitulo\tementa"]
    for n in nomes:
        c = campos(os.path.join(pasta, n))
        ementa = limpa(c.get("ementa", ""))
        if len(ementa) > 300:
            ementa = ementa[:297] + "..."
        linhas.append("\t".join([n, limpa(c.get("numero", "")), limpa(c.get("data", "")),
                                 limpa(c.get("titulo", "")), ementa]))
    escrever(f"indices/{pasta}.tsv", linhas)
    return len(nomes)


def resumo_area(area, contagem):
    linhas = ["pasta\tquantidade\tindice"]
    for pasta in sorted(contagem):
        linhas.append(f"{pasta}\t{contagem[pasta]}\tindices/{pasta}.tsv")
    escrever(f"indices/{area}.tsv", linhas)


def pastas_federais():
    for raiz, dirs, arqs in os.walk("federal"):
        dirs[:] = sorted(d for d in dirs if not d.startswith("_"))
        if any(a.endswith(".md") and not a.startswith("_") for a in arqs):
            yield raiz.replace(os.sep, "/")


def atualizar_federal(pastas):
    for p in pastas:
        indice_federal(p)
    if pastas:  # recontagem da área federal (barato: só lista diretórios)
        resumo_area("federal", {p: sum(1 for n in os.listdir(p) if n.endswith(".md") and not n.startswith("_"))
                                for p in pastas_federais()})


def tudo():
    cont = collections.defaultdict(dict)
    for p in pastas_federais():
        cont["federal"][p] = indice_federal(p)
    resumo_area("federal", cont["federal"])
    # áreas não federais: só caminhos, lidos do git (não precisam estar no disco)
    saida = subprocess.run(["git", "ls-tree", "-r", "--name-only", "-z", "HEAD", "--"] + AREAS[1:],
                           capture_output=True, check=True).stdout.decode("utf-8")
    por_pasta = collections.defaultdict(list)
    for caminho in saida.split("\0"):
        if not caminho.endswith(".md") or "/_" in caminho or '"' in caminho:
            continue
        pasta, nome = caminho.rsplit("/", 1)
        por_pasta[pasta].append(nome)
    for pasta, nomes in por_pasta.items():
        escrever(f"indices/{pasta}.tsv", ["arquivo"] + sorted(nomes, key=chave_ordem))
        cont[pasta.split("/", 1)[0]][pasta] = len(nomes)
    for area in AREAS[1:]:
        resumo_area(area, cont[area])
    print({a: sum(cont[a].values()) for a in AREAS})


if __name__ == "__main__":
    if "--tudo" in sys.argv:
        tudo()
    else:
        sys.exit(__doc__)
