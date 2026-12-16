# CP045-HML.7.39C — Homologação externa controlada do calendário dinâmico

## Objetivo

Comprovar no Mercado Pago, por meio de exatamente uma nova pré-aprovação individual em conta vendedora TESTUSER, se o provedor respeita o trial dinâmico em dias calculado pela regra civil da CP045-HML.7.39B.

## Limites autorizados desta execução

- Uma única chamada `POST /preapproval` para criar uma pré-aprovação individual.
- Status inicial obrigatório: `pending`.
- Mensalidade: R$ 37,00, BRL.
- Trial: calculado dinamicamente em dias; nunca fixado manualmente em 180 ou 182.
- Comprador: conta TESTUSER cujo User ID deve ser conferido pelo operador no painel oficial e cujo e-mail deve coincidir com o pagamento de origem configurado no HML.
- Vendedor: conta TESTUSER brasileira previamente identificada.
- Não enviar `card_token_id`, `account_money` ou `preapproval_plan_id`.
- Omitir `start_date` para não introduzir um segundo calendário independente.
- Não abrir, imprimir, copiar ou compartilhar `init_point`.
- Não abrir checkout, não informar cartão, não autorizar assinatura e não realizar pagamento.
- Não cancelar nem alterar assinaturas preexistentes.
- Não gravar dados no banco AcheTece.
- Não alterar variáveis do Render, não fazer deploy, merge ou publicação.
- Não registrar token ou e-mail do pagador em arquivos ou logs.

A pré-aprovação de teste, se criada e validada, permanecerá `pending` para inspeção. Não deve ser autorizada no checkout.

## Identidades de teste e pagamento de origem

O script valida novamente antes do POST:
- Vendedor: `2569815840`, apelido `TESTUSER573161591`, site `MLB` e marcador `test_user`.
- Comprador esperado configurado: `3938808800`; a auditoria 7.39A.1 confirmou que a assinatura individual consultada retornou esse `payer_id`, mas o arquivo de auditoria não autenticou independentemente a conta compradora no painel oficial.
- Aplicação esperada na pré-aprovação: `4186189273589231`.
- O serviço Render HML possui os nomes de variáveis `ACHETECE_HML_TEST_BUYER_USER_ID`, `ACHETECE_HML_MP_TEST_PAYER_EMAIL` e `ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID`. A listagem do Render retornou apenas os nomes; nenhum valor foi lido.
- A primeira execução do script utilizou um pagamento de origem fixo e encontrou outro `payer.id`; nenhum POST foi executado.
- A segunda versão pesquisou pagamentos genericamente e não encontrou pagamento aprovado correspondente; nenhum POST foi executado.
- A execução seguinte consultou o pagamento de origem configurado (`187868512909`), confirmou o vendedor, mas encontrou `payer.id` diferente de `3938808800`; nenhum POST foi executado.
- Correção atual: o script solicita ao operador o User ID exibido em Mercado Pago Developers > Suas integrações > aplicação > Contas de teste > Comprador, exige que corresponda ao ID configurado, solicita o ID de `ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID` e o e-mail de `ACHETECE_HML_MP_TEST_PAYER_EMAIL` (entrada oculta), e consulta exatamente `GET /v1/payments/{id}`.

Antes de interromper por divergência de comprador, o script imprime no console local o `payer.id` retornado e indicadores de correspondência de status, vendedor, comprador e moeda. Não imprime e-mail, token ou referência. O operador deve comparar esse `payer.id` com o User ID da conta Comprador no painel e com `ACHETECE_HML_TEST_BUYER_USER_ID` no Render HML. O GET valida ID, status `approved`, `collector_id`, `payer.id`, moeda BRL, e-mail TESTUSER e referência no formato AcheTece. O e-mail retornado é comparado ao valor configurado no Render, permanece apenas em memória e nunca é impresso. A aplicação HML V1.9 também exige que a fonte esteja conciliada no banco HML como pagamento anual aprovado, com referência e valor iguais aos registros locais.

Não se rejeita `live_mode=true` isoladamente: o código HML V1.9 documenta que alguns pagamentos legados do Checkout Pro podem retornar esse valor mesmo para comprador TESTUSER. A identidade continua exigindo o vendedor de teste, o comprador confirmado, o pagamento aprovado e o e-mail TESTUSER correspondente.

Se qualquer dado divergir, o script para antes do POST. Não altere o comprador esperado nem substitua o pagamento de origem até identificar qual das duas configurações está divergente.

## Credencial

A documentação oficial do Mercado Pago para teste de Assinaturas informa que as chamadas da API devem usar as credenciais de produção da aplicação pertencente à conta vendedora de teste. Não se deve usar uma credencial de uma conta vendedora real.

O script solicita o Access Token em entrada oculta. Ele não é incluído em argumentos, arquivos, logs ou saída. Não cole o token no ChatGPT.

## Regra de calendário

A janela de reserva começa imediatamente antes da única chamada POST e dura 30 minutos.

1. Calcular o aniversário civil de seis meses no início e no fim da janela.
2. Incluir os instantes imediatamente antes e depois da meia-noite quando a janela atravessar a virada do dia.
3. `M` é o maior aniversário civil encontrado.
4. `D = ceil((M - início_da_reserva) / 24 horas)`.
5. Enviar `auto_recurring.free_trial = { frequency: D, frequency_type: days }`.

No instante local de referência de 16/12/2026 às 09:24 (-03:00), uma janela de 30 minutos resulta em 183 dias. O script recalcula o prazo no momento da execução; não depende desse exemplo.

## Preflight e prevenção de duplicidade

Antes do POST, o script:
1. valida a identidade do vendedor por `GET /users/me`;
2. valida o pagamento de origem por `GET /v1/payments/{id}`;
3. confirma o User ID no painel oficial e valida o pagamento anual de origem configurado no Render HML por GET;
4. interrompe se já existir qualquer registro com a referência exclusiva `CP045-HML-7.39C-CALENDARIO-20261216-01`.

A referência e a chave de idempotência são estáveis. Se a resposta do POST for perdida, o script faz somente GET para tentar localizar o registro. Ele nunca repete automaticamente o POST. Se a conciliação não for conclusiva, não execute novamente até investigar a referência.

## Validação pós-criação

O script consulta `GET /preapproval/{id}` e exige:
- `status=pending`;
- vendedor, comprador e aplicação esperados;
- assinatura individual sem plano;
- mensalidade R$ 37,00 BRL;
- trial em dias igual ao calculado;
- `first_invoice_offset` igual ao trial;
- `next_payment_date` não anterior ao aniversário de seis meses;
- coerência entre `date_created + first_invoice_offset` e `next_payment_date` (tolerância de 1 segundo);
- ausência de `card_id` e `payment_method_id`;
- resumo de cobranças zerado, quando retornado.

Em seguida, consulta:
- `GET /authorized_payments/search?preapproval_id={id}` e exige total zero;
- `GET /v1/payments/search?external_reference={ref}` e exige total zero.

Qualquer campo ausente, paginação incompleta, divergência de identidade, data antecipada, fatura ou pagamento faz a homologação falhar de forma conservadora. Se o POST já tiver sido executado, o script preserva o ID para conciliação e orienta a não executar novamente.

## Como executar

1. Faça checkout da branch `feature/cp045-hml-739c-calendario-dinamico-externo` no repositório AcheTece.
2. Abra Windows PowerShell 5.1 ou PowerShell 7 na raiz do repositório.
3. Execute primeiro o teste offline:

```powershell
.\scripts\CP045_HML_739C_homologar_calendario_dinamico.ps1 -SelfTest
```

4. Se o teste offline aprovar, execute o script de homologação:

```powershell
.\scripts\CP045_HML_739C_homologar_calendario_dinamico.ps1
```

5. Informe o Access Token da conta vendedora de teste quando solicitado.
6. Quando solicitado, consulte no painel oficial o User ID da conta Comprador e digite esse número; deve coincidir com `ACHETECE_HML_TEST_BUYER_USER_ID`.
7. No Render > serviço `achetece-assinaturas-hml` > Environment, copie localmente o valor de `ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID` e informe o ID no PowerShell. Não o envie ao chat.
8. Copie localmente o valor de `ACHETECE_HML_MP_TEST_PAYER_EMAIL` e informe-o na entrada oculta do PowerShell. Não o envie ao chat.
9. O script executará `GET /v1/payments/{id}` e validará a correspondência entre vendedor, comprador, status, moeda e e-mail. Se houver divergência, nenhum POST será executado.
10. Confira os dados calculados e digite exatamente `CRIAR PRE-APROVACAO PENDENTE` somente se autorizar o único POST.
11. Envie o resultado final do console, incluindo o ID da pré-aprovação, mas sem token, e-mail do pagador ou link de checkout.

Se houver bloqueio antes do POST, nenhum registro novo será criado. Se houver resultado inconclusivo depois do POST, não execute o script novamente: envie a saída para conciliação por GET.

## Ambiente Render auditado

A consulta somente leitura ao PostgreSQL HML via ferramenta Render foi bloqueada pela allowlist de IP do banco. Nenhuma regra de rede foi alterada e nenhuma consulta de escrita foi tentada. Portanto, este relatório não afirma ter validado diretamente a linha `BillingPayment/BillingIntent` do pagamento de origem.

O serviço `achetece-assinaturas-hml` está configurado com deploy automático desativado e branch `release/assinaturas-v1`. O último deploy observado estava `live` no commit `5f502dfcd978cb48c46dc4abaaf4e402c788dcd6`. Foram consultados somente os nomes das variáveis de ambiente; seus valores não foram lidos.

Esta homologação é executada localmente pelo script PowerShell diretamente contra a API do Mercado Pago. Não exige deploy nem mudança no serviço Render.

## Referências oficiais

- Testar uma assinatura: https://www.mercadopago.com.br/developers/pt/docs/subscriptions/integration-test/payment-approval
- Criar assinatura: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/create-preapproval/post
- Obter assinatura: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/get-preapproval/get
- Buscar assinaturas: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/search-preapproval/get
- Buscar cobranças: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/authorized-payment-search/get
- Buscar pagamentos: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/search-payments/get

## Correção após bloqueio de identidade

A primeira execução local detectou que o pagamento de origem fixo retornava `payer.id` divergente; nenhum POST foi executado. A segunda tentativa pesquisou pagamentos genericamente e não localizou registros aprovados correspondentes; novamente nenhum POST foi executado.

A revisão do código HML V1.9 revelou a fonte de identidade correta: o pagamento anual aprovado indicado por `ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID`, vinculado no banco HML a um `BillingIntent` anual, com referência e valor conciliados. A aplicação também usa `ACHETECE_HML_MP_TEST_PAYER_EMAIL` e `ACHETECE_HML_TEST_BUYER_USER_ID`. O script foi alinhado a esse fluxo e agora solicita os valores localmente, consulta o pagamento exato por GET e compara o e-mail retornado com o configurado.

## Estado

Implementação do roteiro e script preparada. A homologação externa só estará concluída depois que o operador executar o script, o POST único for confirmado por GET e as consultas de faturas e pagamentos retornarem zero.
