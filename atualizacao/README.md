# Atualização semanal (legislação federal)

Ferramentas próprias deste fork, só com a biblioteca padrão do Python 3 e o `curl`. Não usam os
scripts de `scripts/` do projeto original.

| Arquivo | Papel |
|---|---|
| `atualizar.py` | Rotina da semana: busca as normas novas no Senado, descobre o que elas alteram (normas.leg.br), baixa o texto compilado do Planalto, converte, confere e grava. |
| `acervo.py` | Onde ler e gravar: direto no GitHub (sem clone, um commit por execução) ou num clone local. |
| `planalto2md.py` | Converte uma página do Planalto em Markdown, removendo o texto tachado (redação revogada). |
| `gerar_indices.py` | `--tudo` refaz todos os índices a partir de um clone (a rotina semanal só atualiza as linhas que mudaram). |
| `estado.json` | Normas alteradas que ainda estão sendo reconferidas: o Planalto leva dias para compilar uma alteração, então cada uma é rebaixada por até 5 semanas. |
| `relatorios/AAAA-MM-DD.md` | O que entrou, o que mudou e o que foi rejeitado em cada execução. |

## Rodar

Sem clone (é como a rotina da nuvem roda): o script lê pela API do GitHub só o que precisa (índices
da pasta e do ano, `estado.json` e as normas alteradas) e publica tudo num único commit direto no
`main`. Precisa só destes scripts e do `gh` autenticado com permissão de escrita.

```bash
python3 -I atualizacao/atualizar.py --github GabrielBleite/leis --simular   # só mostra o resumo
python3 -I atualizacao/atualizar.py --github GabrielBleite/leis             # grava e faz o commit
python3 -I atualizacao/atualizar.py --github GabrielBleite/leis --ramo teste   # publica num ramo de teste
```

Na nuvem do Claude Code o proxy bloqueia a API de escrita do GitHub, mas aceita `git push`. Por isso a
rotina roda num clone parcial sem checkout (cerca de 45 MB) com `--git`: lê os objetos pelo git e monta o
commit sem índice nem working tree (`hash-object`, `mktree --missing`, `commit-tree`, `push`):

```bash
git clone --filter=blob:none --no-checkout --depth 1 https://github.com/GabrielBleite/leis.git
cd leis && git checkout HEAD -- atualizacao   # só os scripts
python3 -I atualizacao/atualizar.py --git
```

Com um clone (o repositório inteiro tem 8 GB; basta um clone parcial), o mesmo script lê e grava
no disco e não faz commit:

```bash
git clone --filter=blob:none --sparse https://github.com/GabrielBleite/leis.git
cd leis
git sparse-checkout set --no-cone '/*.md' '/LICENSE' '/federal/' '/indices/federal*' '/atualizacao/'
python3 -I atualizacao/atualizar.py
```

Se outro commit mexer nos mesmos arquivos durante a execução, a publicação é recusada. Nesse caso,
basta rodar de novo.

## Conferências antes de gravar

- Norma nova: o Planalto precisa devolver uma página que tenha "Art. 1".
- Norma alterada: o texto novo é rejeitado, e a versão anterior mantida, se cair para menos de 70% dos
  artigos ou de 50% do tamanho. Normalmente isso indica uma página errada ou quebrada, não uma
  alteração de verdade. As rejeitadas aparecem no relatório para alguém olhar.

## Limites

- Só a esfera federal é atualizada. As outras áreas ficam como no projeto original, até outubro de 2026.
- Portarias, resoluções e instruções normativas federais não entram.
- Artigo revogado ou vetado por inteiro pode aparecer só como "(Revogado pela Lei nº ...)", sem o
  número, porque o Planalto risca o número junto com o texto.
