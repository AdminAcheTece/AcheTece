# CP-GRAT.01 — gratuidade promocional de 90 dias

## Link de divulgação
O link da campanha é:

`https://achetece.com.br/cadastro?campanha=LANCAMENTO90`

O fluxo alternativo `/cadastrar_empresa` também reconhece o mesmo parâmetro.

## Regra de concessão
- O período começa somente após a conclusão do cadastro da malharia.
- Duração fixa de 90 dias corridos, contados do timestamp UTC gravado no cadastro completo.
- A campanha precisa estar presente na sessão do navegador e associada ao ID da empresa criada naquela sessão.
- O benefício é concedido uma única vez; empresas com gratuidade anterior ou assinatura paga ativa não recebem nova concessão.
- Cadastro incompleto não inicia o relógio.
- A gratuidade não altera `status_pagamento`, `data_pagamento`, plano contratado ou registros financeiros.

## Ativação controlada
A feature flag `ACHETECE_GRATUIDADE_90D_ENABLED` permanece desligada por padrão. A aplicação só habilita o benefício após confirmar a presença das colunas de CP-GRAT.01/04 e da tabela de notificações no banco.

## Migração
`sql730/009_cp_gratuidade_90d.sql` adiciona os campos da gratuidade e o índice de vencimento. A migração é aditiva, idempotente e não é executada automaticamente no boot.
