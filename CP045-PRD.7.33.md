# CP045-PRD.7.33 — Ensaio local de contratação individual

O ensaio roda apenas no PostgreSQL descartável do CI. Ele cria uma referência aleatória por reserva, bloqueia conflitos e compara a oferta aceita com a campanha ativa. Verifica também o último pagamento da empresa e o registro vigente de elegibilidade. A ausência de pagamento no cadastro é insuficiente para provar ineditismo.

Para assegurar o período inteiro mesmo se a autorização ocorrer no último instante da reserva, o ensaio calcula a primeira mensalidade somando os meses de calendário ao vencimento da reserva, no horário de Brasília. Essa margem é experimental. É preciso compatibilizar a data com a reconciliação antes de qualquer ativação.

O teste usa uma resposta simulada de assinatura individual pendente sem plano compartilhado. Confere referência, pagador, vendedor, aplicação, moeda, frequência, preço, ambiente, início e próxima cobrança. Exige evidência adicional de uso único, ausência de conversão paga, valor imediato zero e histórico completo sem benefícios ou pagamentos anteriores. Esses campos adicionais pertencem ao ensaio e não são garantias documentadas do Mercado Pago.

A transação sempre reverte. Nenhuma chamada externa, emissão de link ou concessão de acesso ocorre. A fonte de histórico completo por CNPJ e o mecanismo de garantia individual do provedor continuam pendentes. Não conectar a função de simulação ao checkout. Manter as restrições de 7.32, inclusive para links antigos.

Referência consultada no [SDK oficial do Mercado Pago](https://github.com/mercadopago/sdk-nodejs/blob/master/src/clients/preApproval/commonTypes.ts). A data solicitada em start_date, isoladamente, não comprova isenção de cobrança na autorização.
