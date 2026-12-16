# AcheTece — gratuidade manual de lançamento

## Objetivo

Conceder, manualmente e por empresa, um período gratuito de publicação das malharias e de seus teares nas buscas públicas do AcheTece durante o lançamento.

Isto não é um sistema de campanhas promocionais, assinaturas individuais, teste grátis do Mercado Pago ou cobrança recorrente.

## Escopo e separação

- Projeto: exclusivamente AcheTece.
- Não utilizar contas, credenciais, aplicações, bancos, serviços, dados, contratos ou infraestrutura da GL Têxtil.
- Nenhuma chamada ao Mercado Pago é feita para conceder, consultar, renovar ou encerrar a gratuidade.
- Não são usadas contas TESTUSER.
- Não é criada uma nova tabela de campanhas, fila, webhook, scheduler ou motor financeiro.
- O checkout e a cobrança normal de clientes pagantes permanecem inalterados.
- A gratuidade não altera `status_pagamento` nem `data_pagamento`.

## Operação administrativa

Na ficha individual da empresa, em `/admin/empresas/<id>`, o administrador encontra a seção **Gratuidade de lançamento**.

1. Abrir a ficha da malharia.
2. Selecionar a data final do benefício (o formulário sugere seis meses a partir do dia atual).
3. Salvar. A concessão registra a data final, o instante da concessão e o administrador responsável.
4. Para prorrogar, selecionar uma nova data e salvar novamente.
5. Para cancelar antes do prazo, usar **Remover gratuidade**, com confirmação.

A data selecionada é inclusiva no horário de Brasília. Exemplo: se a data escolhida for 16/06, a publicação permanece válida durante todo o dia 16/06 e expira no início de 17/06 (America/Sao_Paulo).

A seleção das malharias é manual. O sistema não impõe quantidade máxima nem abre adesões públicas automáticas. Se for mantida a oferta comercial de lançamento das dez primeiras malharias por seis meses, o administrador controla a lista e a data empresa por empresa.

## Regra de publicação

A vigência gratuita é considerada junto à vigência paga já existente na propriedade `Empresa.assinatura_ativa` e na expressão SQL usada pelas buscas públicas.

- Gratuidade vigente: malharia e teares ativos, completos e não arquivados podem aparecer nas buscas.
- Gratuidade vencida: a consulta pública deixa de retornar os teares automaticamente.
- Não existe tarefa agendada para vencer o benefício.
- Não existe cobrança automática no vencimento.
- A empresa continua podendo entrar no painel e consultar seus dados.
- A empresa pode contratar um plano posteriormente pelo fluxo normal do AcheTece.

A concessão gratuita não reativa uma empresa arquivada; o arquivamento precisa ser tratado separadamente no painel administrativo.

## Persistência mínima

Campos aditivos na tabela `empresa`:

- `acesso_gratuito_ate`: instante exclusivo de encerramento, armazenado com fuso.
- `acesso_gratuito_concedido_em`: instante da última concessão/renovação.
- `acesso_gratuito_concedido_por`: administrador responsável pela última concessão/renovação.

A rotina de bootstrap cria as colunas e o índice de forma idempotente. Não altera registros de pagamento existentes.

## Homologação

O workflow `AcheTece manual launch gratuity` executa os testes do painel administrativo em SQLite descartável, sem secrets e sem serviços externos.

Coberturas:
- acesso administrativo e CSRF;
- concessão e prorrogação com data final válida;
- publicação real do tear através da mesma regra `empresa_publicavel()` usada pelo portal;
- expiração automática sem scheduler;
- status administrativo de gratuidade vigente/encerrada;
- revogação confirmada;
- preservação de `status_pagamento` e `data_pagamento`.

## Limites desta branch

Branch isolada: `feature/achetece-gratuidade-manual-lancamento`.

A implementação e a homologação ocorrem em branch separada. Não executar merge, migração em banco Render ou deploy de produção antes da revisão final e autorização específica.
