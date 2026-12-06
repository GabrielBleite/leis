"""Converte uma página do Planalto (texto compilado) em Markdown no formato do ctresb/leis.

Uso: python -I planalto2md.py <html> <saida.md> <url> <titulo> <tipo> <numero> <data> <urn> [ementa]
Remove redações tachadas (texto revogado/substituído), mantém anotações "(Redação dada...)".
"""
import datetime as dt, html, json, re, sys


def decodificar(raw):
    for enc in ("utf-8", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def remover_tachado(h):
    # tags de tachado podem aninhar; repete até estabilizar
    padroes = [r"(?is)<(strike|s|del)\b[^>]*>(?:(?!<\1\b).)*?</\1\s*>",
               r"(?is)<(span|font|p)\b[^>]*line-through[^>]*>(?:(?!<\1\b).)*?</\1\s*>"]
    for _ in range(10):
        antes = h
        for p in padroes:
            h = re.sub(p, " ", h)
        if h == antes:
            break
    return h


BOILER = re.compile(r"^(Presid[êe]ncia da Rep[úu]blica|Casa Civil|Subchefia para Assuntos Jur[íi]dicos|"
                    r"Secretaria Especial para Assuntos Jur[íi]dicos|Mensagem de veto|Vig[êe]ncia|"
                    r"Texto compilado|Convers[ãa]o da Medida|Regulamento|Produ[çc][ãa]o de efeitos|"
                    r"Este texto n[ãa]o substitui.*|\(?Vide .{0,80}\)?)$", re.I)
HIER = re.compile(r"^(PARTE|LIVRO|T[ÍI]TULO|CAP[ÍI]TULO|SE[ÇC][ÃA]O|Subse[çc][ãa]o)\b[ \w.ºª-]*$", re.I)
ART = re.compile(r"^(Art\.\s*\d+[\w.º°ª-]*\.?)\s*(.*)$")
PAR = re.compile(r"^(§\s*\d+[º°]?|Par[áa]grafo [úu]nico\.?)\s*(.*)$")


def linhas(h):
    h = re.sub(r"(?is)<(script|style|head|title)\b.*?</\1>", " ", h)
    h = re.sub(r"(?is)<!--.*?-->", " ", h)
    h = remover_tachado(h)
    h = re.sub(r"\s+", " ", h)  # quebras de linha do código-fonte não são parágrafos
    h = re.sub(r"(?i)\s*<sup>\s*(?:<[^>]+>\s*)*o\s*(?:<[^>]+>\s*)*</sup>", "º", h)
    h = re.sub(r"(?i)\s*<sup>\s*(?:<[^>]+>\s*)*a\s*(?:<[^>]+>\s*)*</sup>", "ª", h)
    h = re.sub(r"(?i)<br\s*/?>|</?(p|div|h\d|tr|li|table|blockquote)\b[^>]*>", "\n", h)
    h = re.sub(r"(?i)</t[dh]\s*>", " | ", h)
    h = re.sub(r"<[^>]+>", "", h)  # tags inline não separam palavras ("Art. 5</span>7")
    h = html.unescape(h).replace("\xa0", " ")
    out = []
    for ln in h.split("\n"):
        ln = re.sub(r"\s+", " ", ln).strip(" |")
        ln = re.sub(r"\(\s*\)", "", ln).strip()
        ln = re.sub(r"^Art\s+\.\s*", "Art. ", ln)          # "Art . 1º" (páginas antigas)
        ln = re.sub(r"(\d)\s+([º°ª])", r"\1\2", ln)          # "§ 3 º"
        ln = re.sub(r"^(Art\. \d+[º°]?(?:-[A-Z])?)\s*[-–]\s+", r"\1 ", ln)  # "Art. 1º - texto"
        ln = re.sub(r"(\))\s+(Vig[êe]ncia|Produ[çc][ãa]o de efeitos|Regulamento)(?=\s|$)", r"\1", ln).strip()
        if not ln or BOILER.match(ln):
            continue
        out.append(ln)
    return out


def montar_md(ls, titulo):
    corpo = [f"# {titulo}", ""]
    for ln in ls:
        m = ART.match(ln)
        if HIER.match(ln) and len(ln) < 90:
            corpo += [f"#### {ln}", ""]
        elif m:
            corpo += [f"**{m.group(1)}** {m.group(2)}".rstrip(), ""]
        elif (p := PAR.match(ln)):
            corpo += [f"**{p.group(1)}** {p.group(2)}".rstrip(), ""]
        else:
            corpo += [ln, ""]
    return "\n".join(corpo).rstrip() + "\n"


def converter(raw, titulo):
    """HTML do Planalto (bytes) -> (corpo Markdown, número de artigos)."""
    ls = linhas(decodificar(raw))
    # descarta o que vem antes da epígrafe (cabeçalho do portal)
    for i, ln in enumerate(ls):
        if re.match(r"^(LEI|EMENDA|MEDIDA|DECRETO|CONSTITUI|LEI COMPLEMENTAR)", ln, re.I) and i < 40:
            ls = ls[i:]
            break
    return montar_md(ls, titulo), sum(1 for l in ls if ART.match(l))


def frontmatter(titulo, tipo, numero, data, ementa, urn, url):
    y = lambda v: json.dumps(v, ensure_ascii=False)
    fm = ["---", f"titulo: {y(titulo)}", f"tipo: {y(tipo)}", f"numero: {y(numero)}", f"data: {data}",
          f"ementa: {y(ementa)}", "revogada: false", 'versao_texto: "compilada (texto vigente, Planalto)"',
          f"urn: {y(urn)}", f"fonte: {y(url)}", f"baixado_em: {dt.date.today().isoformat()}",
          'atualizado_por: "atualização pós-snapshot (fonte: Planalto)"', "---"]
    return "\n".join(fm) + "\n"


def main():
    src, saida, url, titulo, tipo, numero, data, urn = sys.argv[1:9]
    ementa = sys.argv[9] if len(sys.argv) > 9 else ""
    corpo, n_art = converter(open(src, "rb").read(), titulo)
    md = frontmatter(titulo, tipo, numero, data, ementa, urn, url) + corpo
    open(saida, "w", encoding="utf-8", newline="\n").write(md)
    print(f"{saida}: {n_art} artigos")


if __name__ == "__main__":
    main()
