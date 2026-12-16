# CP-GRAT.02 — Painel administrativo de gratuidades

## Objetivo
Criar uma área administrativa somente para consulta e acompanhamento das gratuidades já registradas no AcheTece.

## Escopo
- Rota protegida: `/admin/gratuidades`.
- Indicadores: gratuidades registradas, vigentes, vencendo nos próximos 7 dias e encerradas.
- Pesquisa por código AcheTece, nome, apelido ou e-mail.
- Filtros por todas, vigentes, vencendo em até 7 dias e encerradas.
- Paginação e acesso à ficha individual da malharia.
- Identificação da origem da concessão; registros antigos sem código são apresentados como legados.
- Inclusão de atalho no menu administrativo.

## Regras
- O painel é somente leitura: não concede, prorroga, cancela ou altera datas.
- Considera todos os registros com data de gratuidade preenchida, incluindo históricos anteriores à campanha automática.
- O vencimento é calculado pela data final já gravada; não há scheduler nem cobrança.
- Nenhuma informação financeira é modificada.
- A rota exige a autenticação administrativa já existente.

## Homologação
Testes automatizados em SQLite descartável cobrem autenticação, indicadores, pesquisa, filtros, situação de vencimento e paginação.
Nenhuma alteração no banco Render, Mercado Pago ou produção.
