# CP045-PRD.7.26 — Verificação experimental da autorização

A rotina local consulta plano e assinatura por GET. O módulo não está conectado
à aplicação. O banco permitido é achetece_cp045_ci em 127.0.0.1. Os testes em
tests/finance_cp045.py usam dados fictícios e transporte simulado.

A implementação pressupõe vínculo explícito preapproval_plan_id, resumo com
zeros explícitos, período grátis no plano, date_created como início do benefício
e next_payment_date exatamente no aniversário mensal. A ausência desses dados
impede a confirmação. Ainda é preciso verificar essas hipóteses diretamente
com o provedor, inclusive o formato das credenciais de teste, o momento real de
autorização e o calendário de seis meses. O prefixo TEST- é um filtro local.
O ambiente e a titularidade das contas devem ser confirmados separadamente.

Antes de integrar a contratação, validar os IDs do recebedor, aplicativo e
pagador por fonte confiável, coletar o aceite versionado e definir reconciliação
para respostas incompletas. O módulo não cria nem cancela assinaturas, não
captura dados de cartão e não usa as variáveis de pagamento da produção.

## Evidência de homologação de 15/12/2026

No serviço achetece-assinaturas-hml, o teste confirmou o vendedor brasileiro
de teste por users/me e consultou preapproval_plan/search e preapproval/search
com HTTP 200. A consulta inicial não encontrou planos. O POST de um plano
AcheTece CP045 HML 6M BRL37 retornou 201. O GET pelo identificador retornou 200
com vendedor, nome, identificador, estado ativo, recorrência mensal em BRL 37,
free_trial de seis meses e init_point presente. A URL não foi aberta.
Execução temporária no commit bcb3f61 da branch release/assinaturas-v1.
Código restaurado em 66d3fd5. O plano de teste foi mantido.

Para continuar, localizar o plano pelo vendedor e nome, conferir a identidade
e os termos atuais e reutilizar o plano. Não recriar ao repetir o teste.
Ainda é necessário validar o vínculo de uma adesão com a reserva, o aceite do
comprador de teste, o calendário efetivo da primeira cobrança, a ausência de
cobrança antecipada e o cancelamento. A consulta de homologação usou as
credenciais configuradas no serviço. O prefixo do token não foi registrado
e a compatibilidade do filtro do módulo local permanece em aberto.

## 7.26B — autorização do comprador de teste

Em 15/12/2026 a assinatura de teste foi localizada pelo plano e relida
pelo identificador. Comprador e recebedor conferidos com a configuração
de homologação. Estado authorized, BRL 37 mensais, criação às 14h27min22s
de Brasília. A próxima cobrança indicada era 13/06/2027 às 14h27min21s.
O checkout mostrou 180 dias e recorrência no dia 13. O módulo financeiro
esperava 15/06/2027, seis meses de calendário. A agenda recebida antecipa
a primeira mensalidade em dois dias e um segundo. Não liberar esse plano
como oferta de seis meses de calendário. O teste cobre a agenda informada
pelo provedor, sem esperar a liquidação de uma mensalidade.

A consulta de faturas não encontrou registros antes e depois do cancelamento.
Os campos de quantidade e valor cobrados do resumo não continham zeros
explícitos. Não interpretar campos ausentes como prova de pagamento ou de
saldo zero. O pedido com canceled recebeu HTTP 400. Após reconfirmar o estado
authorized, a API aceitou cancelled com HTTP 200. Nova consulta confirmou
o cancelamento e conservou next_payment_date. A presença isolada da data
não determina que uma assinatura esteja ativa.

O fluxo usou o link do plano de teste diretamente. Não houve integração
do checkout com reserva, aceite ou acesso de uma empresa em produção.

A releitura independente retornou cancelled e zero faturas. No extrato do
vendedor entre 17h20 UTC e a consulta final de 15/12, o único pagamento
encontrado tinha valor zero, mesmo comprador e estado approved. Não foi
possível atribuí-lo diretamente à assinatura nem comprovar live_mode=false
nesse registro. Não equivale a uma mensalidade. A identificação de teste
se baseou na conta do vendedor, no comprador configurado e no plano HML.
