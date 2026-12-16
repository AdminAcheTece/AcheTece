# CP045-HML.7.39B — Engenharia da estratégia de seis meses de calendário gratuitos

## Escopo desta etapa

Investigação documental e simulação local/offline. Não executa HTTP, não utiliza credenciais, não cria ou altera assinaturas, não gera cobranças, não consulta nem altera bancos Render, não faz merge e não executa deploy.

## Evidência do Mercado Pago

A documentação oficial do Mercado Pago declara que:
- `auto_recurring.free_trial.frequency` é a duração do teste grátis.
- `frequency_type` aceita `days` ou `months`.
- Para o cálculo do período gratuito, um mês equivale a 30 dias.
- O teste grátis não pode ser alterado depois da criação da assinatura.
- A API expõe `first_invoice_offset` como número de dias até a primeira cobrança.
- `next_payment_date` representa a data do próximo débito.
- Em assinatura `pending`, `auto_recurring.start_date` e `end_date` podem ser alterados; isso não torna o teste grátis editável.

Fontes:
- https://www.mercadopago.com.br/developers/pt/docs/subscriptions/resources/glossary
- https://www.mercadopago.com.br/developers/pt/docs/subscriptions/subscription-management
- https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/create-preapproval/post
- https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/get-preapproval/get

## Evidência real recuperada na CP045-HML.7.39A.1

A consulta autenticada somente GET encontrou uma assinatura individual pendente:
- mensalidade: R$ 37,00;
- `free_trial.frequency=182`, `frequency_type=days`;
- `first_invoice_offset=182`;
- `start_date=2027-06-15T17:32:51-03:00`;
- `next_payment_date=2027-06-15T17:02:51-03:00`;
- diferença entre `next_payment_date` e `start_date`: 30 minutos;
- nenhuma fatura retornada na pesquisa completa;
- identidade de vendedor, comprador e aplicação conferida;
- o campo `live_mode` não veio na resposta, portanto o modo de teste foi estabelecido pela identidade da conta vendedora de teste e pela aplicação de homologação, não por esse campo.

A evidência demonstra que não se deve usar `start_date` como substituto da validação de `next_payment_date`. Também demonstra que 182 dias não protegem a janela de reserva de 30 minutos deste caso.

## Regra comercial adotada para simulação\n\nPara qualquer instante de criação do provedor `c` dentro da reserva `[t0,t1]`, a data mínima contratual é `M = max( aniversário_seis_meses(t) para t em [t0,t1] )`. O motor escolhe `D = ceil((M - t0) / 24h)`. Como `c >= t0`, a primeira cobrança calculada pelo offset em dias (`c + D dias`) nunca antecede `M`. Como `c - t0 <= 30 minutos` e o arredondamento acrescenta menos de 24 horas, a sobre-entrega máxima é inferior a 24h30m. O cálculo inclui os pontos imediatamente antes e depois da meia-noite, pois o ajuste de dias 29–31 ao último dia do mês de destino pode tornar a função de aniversário não monotônica na virada do dia.

Definição: seis meses de calendário são calculados a partir do instante de início da reserva, com ancoragem civil no fuso `America/Sao_Paulo` e ajuste para o último dia válido do mês de destino (ex.: 31/08 + 6 meses = 28/02 ou 29/02, conforme o ano).

Para proteger toda a janela de reserva de até 30 minutos:
1. Calcular o aniversário de seis meses do início e do fim da janela.
2. Definir `minimo_calendario` como o maior dos dois instantes.
3. Calcular `dias_trial = ceil((minimo_calendario - reserva_inicio) / 24 horas)`.
4. Usar o trial individual em dias: `free_trial.frequency=dias_trial`, `frequency_type=days`.
5. O corpo candidato omite `start_date`, evitando duas datas de agendamento que possam divergir. A decisão efetiva depende da leitura de `next_payment_date` após a criação futura, antes de liberar qualquer link de checkout.

Para uma reserva iniciada em 15/12/2026 às 17:02:51 e encerrada 30 minutos depois:
- aniversário de seis meses após o fim da janela: 15/06/2027 às 17:32:51;
- trial necessário: 183 dias;
- primeira cobrança teórica a partir do início da janela: 16/06/2027 às 17:02:51;
- margem adicional teórica: 23h30;
- trial de 182 dias: 30 minutos antes do mínimo contratual.

A margem máxima teórica é de até 24 horas e 30 minutos: até 24 horas pela granularidade inteira em dias, mais a janela de reserva de até 30 minutos. A análise também considera a descontinuidade do aniversário civil na virada do dia quando o mês de destino exige ajuste para o último dia válido. É sobre-entrega, nunca antecipação. O prazo exibido no checkout/termo deve ser a data efetivamente retornada e validada pelo provedor, não uma data inferida apenas pelo cálculo local.

## Resultado adicional da simulação de borda\n\nA primeira execução do workflow encontrou um limite superior de margem subestimado pelo próprio teste (24h em vez de 24h30m). A causa foi uma janela que cruza meia-noite no fim do mês: a função civil precisa considerar o instante imediatamente anterior à meia-noite, pois o ajuste do dia 31 para o último dia do mês de destino pode fazer o aniversário civil retroceder no relógio. A implementação existente `prazo()` já considera esse ponto; a faixa máxima de aceitação do simulador foi corrigida para 24h30m + 1 segundo e foi acrescentado um teste específico de 30/03/2027 23:59:30 a 31/03/2027 00:29:30.\n\n## Pré-validação obrigatória para futura integração

Uma futura criação de assinatura só poderá disponibilizar `init_point` depois de uma consulta GET de confirmação que valide:
- vendedor, aplicação e pagador esperados;
- conta de teste/ambiente correto;
- assinatura individual, `status=pending`, sem plano;
- `free_trial` em dias exatamente igual ao cálculo;
- `first_invoice_offset` coerente;
- `next_payment_date >= minimo_calendario`;
- se `start_date` vier na resposta, que não contradiga `next_payment_date`;
- pesquisa completa de faturas com total zero;
- ausência de valores cobrados ou pendentes, quando o resumo estiver disponível.

Qualquer ausência, divergência, paginação incompleta ou erro de API mantém checkout bloqueado e exige conciliação. Depois que o comprador concluir o checkout, deve haver nova leitura da assinatura e das faturas antes de confirmar o contrato e liberar o acesso.

## Risco operacional que permanece aberto

A documentação informa que assinaturas `pending` por mais de três meses são canceladas automaticamente. A evidência 7.39A.1 mostra que o próximo débito é calculado a partir da criação da assinatura e do offset de dias. Portanto, o relógio da gratuidade pode avançar enquanto a assinatura ainda está `pending`, antes de o comprador concluir o checkout. Um link pendente não pode ser tratado como reserva válida por tempo indeterminado. A etapa seguinte deve: criar a pré-aprovação somente quando o comprador estiver pronto para concluir; impor janela curta de conclusão; invalidar/cancelar pré-aprovações pendentes abandonadas; confirmar por GET o estado `cancelled` antes de liberar a vaga; e manter `reconciliacao` se o encerramento não puder ser comprovado. A documentação informa que assinaturas `pending` há mais de três meses são canceladas automaticamente, mas esse prazo não é adequado como janela comercial de reserva.

## Evidências da homologação offline\n\nWorkflow GitHub Actions: https://github.com/AdminAcheTece/AcheTece/actions/runs/49782123529\n\n- Resultado: SUCCESS.\n- Testes: 12/12 aprovados.\n- Varredura: 32.877 cenários, cobrindo cada dia de 2027 a 2036, três horários de início e três instantes possíveis de criação dentro da reserva.\n- Trial dinâmico observado na varredura: 182 a 185 dias.\n- Trial fixo de 180 dias anteciparia a data mínima em 10.959/10.959 cenários.\n- Trial fixo de 182 dias anteciparia em 8.418/10.959 cenários.\n- Caso histórico de 15/12/2026: 183 dias são necessários para cobrir a reserva de 30 minutos; 182 dias antecipam em 30 minutos.\n- Caso de virada do mês: reserva 30/03/2027 23:59:30–31/03/2027 00:29:30 aprovada com 185 dias e limite de sobre-entrega de 24h30m.\n- O teste valida também o bloqueio de checkout diante de datas antecipadas, divergência de offset, identidade incorreta, modo produção, faturas ou paginação não comprovadas.\n\nA primeira execução falhou porque o limite superior do próprio teste assumia 24 horas e ignorava os 30 minutos de janela de reserva. A implementação de cálculo já considerava a descontinuidade de meia-noite; o limite do simulador foi corrigido para 24h30m + 1 segundo. A execução final, incluindo teste específico de virada de mês e consistência de `first_invoice_offset`, foi aprovada.\n\n## Resultado desta etapa

Esta etapa comprova matematicamente o algoritmo de calendário e define os controles fail-closed, mas não comprova o comportamento do provedor em uma nova assinatura. A validação externa ainda exigirá uma homologação financeira controlada, expressamente autorizada, sem qualquer uso em produção.
