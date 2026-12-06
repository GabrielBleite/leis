# Guia para assistentes de IA: como consultar este acervo

Este repositório tem a legislação brasileira em Markdown: Constituição, leis e demais normas federais,
estaduais e municipais, atos de órgãos reguladores, jurisprudência vinculante e tratados.
São cerca de 1,2 milhão de arquivos (8 GB). **Não clone o repositório inteiro**: leia os arquivos
pela URL "raw", seguindo os passos abaixo.

URL base de leitura:

```
https://raw.githubusercontent.com/GabrielBleite/leis/main/<caminho>
```

## Passo a passo

1. **Constituição**: `constituicao.md`, com o texto compilado e todas as emendas.
2. **Escolha a área** e leia o índice dela, que lista as pastas e quantas normas cada uma tem:
   `indices/federal.tsv`, `indices/estaduais.tsv`, `indices/municipais.tsv`, `indices/reguladores.tsv`,
   `indices/jurisprudencia.tsv` ou `indices/tratados.tsv`.
3. **Leia o índice da pasta** (`indices/<pasta>.tsv`) para achar o arquivo:
   - no federal, cada linha tem arquivo, número, data, título e ementa; dá para procurar pelo assunto;
   - nas demais áreas, só o nome do arquivo, que já traz o tipo, o número e o ano.
4. **Leia a norma** em `<pasta>/<arquivo>`. O cabeçalho YAML de cada norma traz `titulo`, `data`, `ementa`, `urn`
   e `fonte`, o link oficial. Cite a fonte ao responder.

### Caminhos federais (padrão)

`federal/<tipo>/<ano>/<prefixo>-<número>-<AAAA-MM-DD>.md`

| Tipo | Pasta | Prefixo |
|---|---|---|
| Lei ordinária | `leis-ordinarias` | `lei` |
| Lei complementar | `leis-complementares` | `lcp` |
| Decreto | `decretos` | `dec` |
| Decreto-lei | `decretos-lei` | `del` |
| Medida provisória | `medidas-provisorias` | `mpv` |
| Emenda constitucional | `emendas-constitucionais` | `emc` |

Exemplos:
- Código Civil: `federal/leis-ordinarias/2002/lei-10406-2002-01-10.md`
- CDC: `federal/leis-ordinarias/1990/lei-8078-1990-09-11.md`
- LGPD: `federal/leis-ordinarias/2018/lei-13709-2018-08-14.md`
- CLT: `federal/decretos-lei/1943/del-5452-1943-05-01.md`
- Reforma tributária: `federal/leis-complementares/2025/lcp-214-2025-01-16.md`

Se você sabe o número e o ano mas não a data, leia `indices/federal/<tipo>/<ano>.tsv` e procure o número.

## Atualização e confiabilidade

- **Federal**: atualizado toda semana a partir do Senado e do Planalto. Normas novas e alterações
  entram como texto compilado vigente. Os relatórios de cada semana ficam em `atualizacao/relatorios/`.
- **Estaduais, municipais, reguladores, jurisprudência e tratados**: estão como no projeto original,
  coletados até o fim de outubro de 2026. Podem não ter alterações mais recentes.
- Os textos são convertidos automaticamente e **não substituem o Diário Oficial**. Se a resposta
  depender de redação exata ou de vigência, confira no link `fonte:` do cabeçalho e avise o usuário.
- Artigo revogado aparece com a nota "(Revogado pela Lei nº ...)". Redação nova traz "(Redação dada pela ...)".
