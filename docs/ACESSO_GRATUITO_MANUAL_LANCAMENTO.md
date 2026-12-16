# AcheTece — campanha automática LANCAMENTO90

## Objetivo

Conceder automaticamente 90 dias corridos de publicação gratuita às novas malharias que concluírem o cadastro a partir do link oficial:

`https://www.achetece.com.br/cadastro?campanha=LANCAMENTO90`

A gratuidade começa somente depois da validação e gravação bem-sucedida dos dados completos da empresa. A criação inicial da conta, isoladamente, não inicia a contagem.

## Escopo e separação

- Projeto exclusivamente AcheTece.
- Não utilizar contas, credenciais, aplicações, bancos, serviços, dados, contratos ou infraestrutura da GL Têxtil.
- Não chamar o Mercado Pago para conceder a gratuidade.
- Não usar contas TESTUSER.
- Não criar motor genérico de campanhas, fila, webhook, scheduler ou motor financeiro nesta etapa.
- Não alterar checkout, cobrança ou assinaturas existentes.
- Não alterar `status_pagamento` nem `data_pagamento`.

## Funcionamento

1. A pessoa acessa o link com `campanha=LANCAMENTO90`.
2. O servidor valida o código e marca a sessão.
3. A pessoa conclui a criação inicial da conta.
4. A sessão vincula a campanha ao ID da empresa recém-criada.
5. O prazo só começa quando os dados completos da empresa são validados e salvos.
6. O sistema registra início, fim, origem e concessor técnico.
7. A marca de campanha é consumida após a conclusão, impedindo reaproveitamento na edição futura de empresa existente.

Prazo: exatamente 90 × 24 horas a partir do instante UTC de conclusão do cadastro. A expiração é exclusiva: ao atingir o instante final, a publicação deixa de ser elegível pela regra de vigência existente.

Cadastros sem o código oficial não recebem gratuidade. A campanha não reinicia por atualização de perfil, novo acesso ou reenvio de formulário.

## Persistência

Reutiliza os campos já publicados:
- `acesso_gratuito_ate`: instante UTC de encerramento.
- `acesso_gratuito_concedido_em`: instante UTC de início.
- `acesso_gratuito_concedido_por`: identificador técnico da concessão.

Adiciona:
- `acesso_gratuito_origem`: código `LANCAMENTO90`.

A coluna nova é adicionada por bootstrap idempotente. Os registros manuais anteriores são preservados e continuam sujeitos à data de expiração originalmente registrada.

## Correção da concessão manual publicada

As rotas administrativas de concessão, prorrogação e remoção manual respondem HTTP 410. A ficha administrativa mantém apenas consulta histórica, sem controles de alteração. Nenhum registro legado é apagado ou convertido automaticamente.

## Regra de publicação

A campanha utiliza a regra existente `Empresa.assinatura_ativa` / `empresa_publicavel()`. Gratuidade vigente permite publicação de malharias e teares ativos, completos e não arquivados. Após o vencimento, a publicação é bloqueada sem remover acesso ao painel nem alterar dados financeiros.

## Homologação

O workflow CP-GRAT.01 executa compilação e testes em banco SQLite descartável, sem secrets, serviços externos ou ambiente de produção.

Coberturas:
- captura e validação do código da campanha;
- concessão somente após cadastro completo;
- cálculo exato de 90 dias;
- cadastro sem campanha não recebe gratuidade;
- formulário incompleto não inicia o prazo;
- consumo da campanha após conclusão;
- rotas manuais desativadas;
- histórico manual preservado;
- pagamento e data do pagamento inalterados.

## Limites

Branch isolada: `feature/cp-grat-01-gratuidade-automatica-90-dias`.

Não executar merge, migração em banco Render, alteração no Mercado Pago ou deploy de produção nesta etapa.
