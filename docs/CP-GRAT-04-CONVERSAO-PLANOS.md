# CP-GRAT.04 — conversão para planos mensal e anual

## Objetivo
Permitir que uma malharia com gratuidade vigente ou encerrada contrate os planos mensal ou anual pelo checkout já integrado ao Mercado Pago, sem perder os dias gratuitos restantes nem duplicar a ativação por webhooks repetidos.

## Valores
- Mensal: R$ 37,00 (configurável por `PLAN_MONTHLY`).
- Anual: R$ 377,40 (configurável por `PLAN_YEARLY`).
- Os valores padrão do código correspondem à tabela comercial aprovada; variáveis de ambiente podem sobrescrevê-los.
- O checkout e a consulta exigem credencial própria do AcheTece.
- Em produção, somente `ACHETECE_MP_ACCESS_TOKEN` é aceito; o recebedor deve ser identificado por `ACHETECE_MP_COLLECTOR_ID`.
- A única compatibilidade com `MP_ACCESS_TOKEN` e `MP_COLLECTOR_ID` é restrita ao HML sandbox quando `ACHETECE_BILLING_ENV=sandbox`, `ACHETECE_HML_EXPECTED_DB_NAME=achetece_release_v1_test` e `ACHETECE_MP_TEST_TOKEN_CONFIRMED=1` estão simultaneamente ativos.
- A validação do pagamento exige correspondência de `collector_id`, `live_mode`, moeda, valor, referência externa e identificador.
- Em sandbox, o comprador deve corresponder ao `ACHETECE_HML_TEST_BUYER_USER_ID` configurado para a conta TESTUSER autorizada.
- Ausência ou divergência de qualquer identidade financeira impede a ativação.

## Contrato local de checkout
Cada checkout gera um registro `checkout_contrato` com referência externa exclusiva, empresa, plano, valor, moeda, preferência e situação.
A referência externa segue o formato `achetece:{empresa_id}:{plano}:{nonce}`.
O webhook consulta o pagamento no Mercado Pago e só ativa a assinatura quando:
- A referência externa corresponde ao contrato local.
- O plano e a empresa correspondem ao contrato.
- O status retornado pelo provedor é `approved`.
- A moeda é BRL e o valor recebido coincide com o valor contratado.
- O identificador de pagamento ainda não foi aplicado ao contrato.

A tabela possui unicidade na referência externa e no identificador do pagamento. Webhooks repetidos para o mesmo pagamento não reiniciam nem estendem o prazo.

## Preservação do período gratuito
A data real do pagamento permanece em `data_pagamento`.
O início da vigência paga é registrado separadamente em `assinatura_inicio_em`:
- Se a gratuidade ainda estiver vigente, o plano pago começa imediatamente após seu término.
- Se a gratuidade já terminou, o plano começa na aprovação do pagamento.
- Se houver assinatura paga vigente, a nova contratação começa após a vigência atual.

As regras Python e SQL de elegibilidade, visibilidade pública, situação administrativa e vencimento passam a considerar `assinatura_inicio_em`, com fallback para `data_pagamento` nos registros antigos.

## Compatibilidade
- Checkouts legados com referência antiga continuam no fluxo anterior.
- Novos checkouts usam contrato local.
- Flags ED02 de homologação ativas bloqueiam o novo caminho CP-GRAT.04 para não contornar a guarda financeira isolada.
- Não ativar nem modificar flags ED02 nesta etapa.

## Homologação
Testes SQLite descartáveis e mocks locais cobrem:
- Criação de preferência mensal e anual com valor e plano corretos.
- Associação do contrato à empresa e à referência externa.
- Pagamento aprovado com validação de recebedor, comprador TESTUSER, ambiente live/sandbox, moeda e valor.
- Início da vigência paga após o término da gratuidade.
- Continuidade da assinatura após expiração da gratuidade.
- Idempotência de webhook repetido.
- Rejeição de valor divergente sem ativação.
- Nenhuma chamada real ao Mercado Pago e nenhum envio real de e-mail.

## Limites
- Não usar credenciais reais nem contas TESTUSER.
- A variável `ACHETECE_MP_ACCESS_TOKEN` deverá ser configurada futuramente com credencial pertencente exclusivamente ao AcheTece; não reutilizar token da GL Têxtil.
- Não usar conta, dado, contrato, serviço ou infraestrutura da GL Têxtil.
- Não alterar o Mercado Pago real, Render, banco de produção, checkout em produção ou webhooks de produção.
- Não fazer merge nem deploy nesta etapa.
