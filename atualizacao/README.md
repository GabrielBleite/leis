# Atualização semanal (legislação federal)

Ferramentas próprias deste fork, só com a biblioteca padrão do Python 3 e o `curl`. Não usam os
scripts de `scripts/` do projeto original.

| Arquivo | Papel |
|---|---|
| `atualizar.py` | Rotina da semana: busca as normas novas no Senado, descobre o que elas alteram (normas.leg.br), baixa o texto compilado do Planalto, converte, confere e grava. |
| `planalto2md.py` | Converte uma página do Planalto em Markdown, removendo o texto tachado (redação revogada). |
| `gerar_indices.py` | Gera `indices/`; `--tudo` refaz todos os índices. |
| `estado.json` | Normas alteradas que ainda estão sendo reconferidas: o Planalto leva dias para compilar uma alteração, então cada uma é rebaixada por até 5 semanas. |
| `relatorios/AAAA-MM-DD.md` | O que entrou, o que mudou e o que foi rejeitado em cada execução. |

## Rodar

Não clone o repositório inteiro (8 GB). Um clone parcial só com o federal basta:

```bash
git clone --filter=blob:none --sparse https://github.com/GabrielBleite/leis.git
cd leis
git sparse-checkout set --no-cone '/*.md' '/LICENSE' '/federal/' '/indices/federal*' '/atualizacao/'
python3 -I atualizacao/atualizar.py            # ou --simular para não gravar
git add -A federal constituicao.md indices atualizacao
git commit -m "atualiza legislação federal (AAAA-MM-DD)"
```

`git sparse-checkout` com `--no-cone` aceita padrões: baixa só os arquivos que casam, e o resto
do histórico continua no servidor.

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
