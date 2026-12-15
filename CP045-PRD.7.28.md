# CP045-PRD.7.28 — Acesso das malharias

## Ensaio no Render

O receptor isolado em https://achetece-assinaturas-hml.onrender.com/hml/cp045/webhook observa assinaturas de teste. No painel do Mercado Pago, usar o simulador de Webhooks da aplicação de teste. Registrar horário, tópico, HTTP 200 e marcador CP045HML728 assinatura_valida no Render. Não registrar chaves nem o corpo. Sem assinatura espera-se 401. O simulador comprova transporte e assinatura. Para comprovar o ciclo financeiro ainda é preciso correlacionar entregas de uma assinatura de teste com a API do vendedor e com o histórico de acesso. O observador não grava eventos no AcheTece.

## Ensaio local

Executar tests/cp045_ci.sh apenas no PostgreSQL descartável configurado pelo workflow CP045. A migração 008 depende da 007. CP045_ACCESS_HML=true exige o banco achetece_cp045_ci em loopback, modo loopback-test, ED01_HOMOLOGACAO=true e ausência de RENDER_SERVICE_ID. O operador de campanhas não recebe permissão de executar a função.

O teste access_cp045 usa requisição assinada localmente, repetição, consulta simulada ao provedor e relógio controlado. Conferir CP045_WEBHOOK_PORTAL_OK e CP045_PORTAL_OK. Validar o painel e a busca de teares com a mesma vigência. Preservar login, edição, arquivamento e vigência legada independente. Impedir checkout avulso concorrente.

- Gratuidade até o instante contratado. Seis meses civis e 180 dias são calendários diferentes.
- Primeira recusa inicia cinco dias corridos de tolerância. Depois, suspender publicação. Aprovação reconciliada restabelece a vigência do ciclo.
- Aos 30 dias de inadimplência, sinalizar cancelamento pendente. A projeção não envia pedidos ao provedor. Confirmado o cancelamento, respeitar a vigência gratuita ou paga restante.
- Divergência, contestação ou estorno exigem conciliação antes de liberar o benefício.

## Antes de liberar

Conectar o processamento a um ambiente de homologação isolado com banco, validar a entrega real e o reprocessamento, testar o agendamento do cancelamento e a confirmação pelo provedor. Não habilitar o modo local no Render. As migrações 007 e 008 seguem pendentes em produção.
