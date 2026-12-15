# CP045-PRD.7.27 — Homologação de notificações e conciliação

A migração 007 depende da 006. Cria as tabelas intencao, caixa e processamento
no esquema cp045_fin, sem conceder acesso ao operador administrativo. A versão
atual funciona exclusivamente com o banco local achetece_cp045_ci. A aplicação
comercial e seu webhook de pagamentos avulsos permanecem independentes.

## Prazos e aceite

O servidor chama preparar após reservar e antes de contatar o provedor. A conta,
o aplicativo, o pagador e a referência à prova do aceite devem vir de fontes
confiáveis. A gravação é atômica com a transição da reserva. O padrão meses
mantém o aniversário em São Paulo e o último dia válido em meses curtos.
A campanha de seis meses rejeita o calendário observado em 15/12/2026 com
primeira cobrança em 13/06/2027. A oferta comercial permanece inalterada.

A opção dias180 serve para simular uma oferta distinta, aceita explicitamente
antes da autorização. Restrita à configuração piloto de seis meses, permite
um segundo de arredondamento na mesma data de São Paulo. Usa o vencimento
confirmado para acesso, lembretes e ciclos seguintes. O teste não aprova a
substituição comercial nem habilita esse modo no painel. Divergências não
alteram o benefício local. Uma divergência após autorização exige tratar a
assinatura externa antes que o provedor cobre.

## Caminho da entrega

1. Registrar criar_blueprint em uma aplicação Flask isolada com uma fábrica
   de conexões novas e segredo de teste em bytes. Não há registro em main.py.
   O POST /hml/cp045/webhook aceita data.id na query, x-request-id e
   x-signature com ts em segundos e v1. HMAC-SHA256 usa o manifesto do
   Mercado Pago. Janela local de cinco minutos e corpo limitado a 16 KiB.
   O código exige live_mode falso na mensagem. Conferir o formato em uma
   entrega legítima antes de adaptar a política de homologação.
2. HTTP 202 indica persistência da entrega. A assinatura não autentica todos
   os campos do corpo. Somente tópico e identificador orientam a consulta.
   A fila retém o hash do identificador de requisição e o identificador de
   recurso, sem corpo bruto, credenciais ou dados de cartão.
3. Chamar processar com conexão exclusiva e função de consulta autenticada.
   Uma execução trata uma linha, com bloqueio SKIP LOCKED. Usar a transação
   externa curta. A consulta HTTP tem timeout e ocorre sob bloqueio da linha
   da fila. O trabalhador deve concluir o commit antes de buscar a próxima.
   Cada tentativa possui registro próprio. As esperas são 30, 60, 120 e 240
   segundos. A quinta falha envia para revisão. Não há agendador implantado.
4. O provedor deve comprovar o vínculo entre reserva, assinatura, plano,
   recebedor, aplicativo e comprador. Para uma mensalidade, conferir ainda
   fatura, pagamento, BRL, centavos, captura e competência. Um pagamento sem
   identificador da fatura não concede acesso. Estornos e contestações vão
   para conciliação. O cancelamento validado conserva o período gratuito
   ou pago, mesmo se next_payment_date continuar preenchida.
5. Chamar reconciliar para uma assinatura local conhecida quando faltarem
   eventos. Uma busca incompleta ou acima de 100 faturas exige revisão.
   A lista apenas agenda consultas individuais. Resultados não substituem
   a confirmação de cada recurso. O fluxo não cancela no provedor nem envia
   e-mails. Os testes exercitam a recepção do cancelamento já confirmado.

## Verificação antes de liberar

Executar tests/cp045_ci.sh em PostgreSQL 18 descartável. A suíte usa cliente
Flask e respostas simuladas, sem chamadas financeiras. O teste anterior de
checkout não demonstrou vínculo por referência externa, payload de webhook
assinado, presença de todos os campos exigidos nem mensalidade liquidada.
Ainda são necessários um receptor isolado no Render, segregação de papéis,
agendamento, homologação de entregas reais e definição comercial do prazo.
Não aplicar 007 em produção nesta revisão.
