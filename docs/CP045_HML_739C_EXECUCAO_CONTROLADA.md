# CP045-HML.7.39C — Homologação externa controlada do calendário dinâmico

## Objetivo

Comprovar no Mercado Pago, por meio de exatamente uma nova pré-aprovação individual em conta vendedora TESTUSER, se o provedor respeita o trial dinâmico em dias calculado pela regra civil da CP045-HML.7.39B.

## Limites autorizados desta execução

- Uma única chamada `POST /preapproval` para criar uma pré-aprovação individual.
- Status inicial obrigatório: `pending`.
- Mensalidade: R$ 37,00, BRL.
- Trial: calculado dinamicamente em dias; nunca fixado manualmente em 180 ou 182.
- Comprador: conta TESTUSER CP045, User ID `3938808800`, confirmada pelo operador no painel oficial. O e-mail é copiado diretamente do perfil após login nessa conta, digitado duas vezes em entrada oculta e validado pelo padrão TESTUSER. O GET da pré-aprovação confirma `payer_id` após o único POST.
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

## Identidades de teste e e-mail do comprador CP045

O script valida novamente antes do POST:
- Vendedor: `2569815840`, apelido `TESTUSER573161591`, site `MLB` e marcador `test_user`.
- Comprador CP045: `3938808800`, confirmado pelo operador no painel Mercado Pago Developers > AcheTece Staging > Contas de teste > Comprador.
- Aplicação esperada na pré-aprovação (N.º da aplicação exibido em Dados das credenciais de teste da AcheTece Staging): `3925551359470237`.
- Existe uma segunda conta compradora HML, `2564853871`, utilizada historicamente pelo serviço de homologação e pelo pagamento anual de origem `187868512909`. Essa conta não é o comprador CP045 e não deve ser reutilizada nesta execução.
- O serviço Render HML mantém variáveis históricas `ACHETECE_HML_TEST_BUYER_USER_ID`, `ACHETECE_HML_MP_TEST_PAYER_EMAIL` e `ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID`. Seus valores não são alterados nem utilizados pelo script CP045.

### Fonte de identidade do comprador

A conta CP045 foi aberta pelo operador em sessão separada do navegador, com as credenciais de teste mostradas no painel oficial. O e-mail foi consultado diretamente em Perfil > Dados pessoais dessa mesma conta.

O script solicita:
1. O User ID mostrado no painel e compara com `3938808800`.
2. Uma confirmação explícita de que o e-mail foi copiado do perfil após login nessa conta.
3. O e-mail duas vezes, ambas com entrada oculta.
4. Validação de igualdade entre as duas entradas e do formato de e-mail TESTUSER aceito pelo projeto.

O e-mail não é exibido, gravado em arquivo ou enviado ao Render. O script não usa o pagamento de origem da conta compradora antiga como prova de identidade.

Essa estratégia é alinhada ao contrato público do Mercado Pago: `payer_email` é obrigatório na criação de assinatura e o `payer_id` é o identificador do assinante criado a partir do e-mail usado. O fluxo pós-criação faz `GET /preapproval/{id}` e exige que o `payer_id` retornado seja exatamente `3938808800`. Se a API associar o e-mail a outro comprador, a homologação falha e o ID criado é preservado para conciliação; o script não cancela nem repete o POST.

A documentação oficial também descreve que as contas vendedora e compradora devem ser contas de teste do mesmo país e que uma assinatura pendente é criada sem meio de pagamento, permanecendo `pending` até o comprador definir o meio de pagamento no checkout. Nesta homologação o checkout não será aberto.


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
2. confirma o User ID do comprador CP045 no painel oficial e solicita o e-mail copiado do perfil dessa conta em duas entradas ocultas;
3. valida o formato TESTUSER e pesquisa pré-aprovações existentes por `payer_email` e valor, filtrando depois pela referência exclusiva;
4. interrompe se já existir qualquer registro com a referência `CP045-HML-7.39C-CALENDARIO-20261216-01`.

A referência e a chave de idempotência são estáveis. Se a resposta do POST for perdida, o script faz somente GET para tentar localizar o registro. Ele nunca repete automaticamente o POST. Se a conciliação não for conclusiva, não execute novamente até investigar a referência.

## Conciliação adicional do application_id

A pré-aprovação criada em 16/12/2026 foi conciliada por uma rotina independente, somente GET. O comprador, vendedor, status, referência, recorrência, trial, datas e ausência de faturas/pagamentos foram confirmados. A única divergência restante foi `application_id`.

O valor esperado atualmente no script é `4186189273589231`. Não altere essa constante apenas para fazer o teste passar. O campo `application_id` retornado pela API identifica a aplicação/integração que originou a assinatura.

Para resolver:
1. Atualize a branch e execute `scripts/CP045_HML_739C_reconciliar_preapproval_somente_GET.ps1` novamente. A versão diagnóstica imprime o `application_id` retornado e o esperado, sem expor token, e-mail ou link de checkout.
2. Entre na conta vendedora TESTUSER `2569815840` e abra Suas integrações. A documentação oficial de Assinaturas determina que a aplicação seja criada dentro da própria conta vendedora de teste e que as chamadas usem as credenciais de produção dessa aplicação.
3. Abra a aplicação AcheTece criada nessa conta e confira o identificador público da aplicação/Client ID em seus dados ou credenciais. Não copie nem compartilhe o Access Token.
4. Compare o identificador do painel com o `application_id` retornado pelo GET. Se o ID do painel corresponder ao retornado, a constante esperada no script estava incorreta e poderá ser corrigida após confirmação. Se não corresponder, investigue qual aplicação gerou a pré-aprovação e se o token utilizado veio da aplicação correta.
5. Não crie outra assinatura, não repita o POST, não abra checkout e não altere/cancele a pré-aprovação existente.

O campo `live_mode` ausente não é, isoladamente, uma falha: a identidade do vendedor como conta TESTUSER foi confirmada por `GET /users/me`. Para Assinaturas, o Mercado Pago orienta usar as credenciais de produção da aplicação criada na conta vendedora de teste.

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
6. Confirme o User ID `3938808800` exibido no painel oficial.
7. Confirme que o e-mail foi copiado do perfil após login na conta `AcheTece CP045 Comprador`.
8. Digite o e-mail do perfil duas vezes nas entradas ocultas do PowerShell. Não o envie ao chat nem o grave no Render.
9. O script validará o formato TESTUSER, pesquisará duplicidade por e-mail e referência, e exibirá o calendário calculado sem revelar o e-mail.
10. Confira os dados calculados e digite exatamente `CRIAR PRE-APROVACAO PENDENTE` somente se autorizar o único POST.
11. O script consultará a pré-aprovação por GET e exigirá `payer_id=3938808800`, `status=pending`, ausência de cartão/plano, trial e datas corretos, além de zero faturas e zero pagamentos.
12. Envie o resultado final do console, incluindo o ID da pré-aprovação, mas sem token, e-mail do pagador ou link de checkout.

Se houver bloqueio antes do POST, nenhum registro novo será criado. Se houver resultado inconclusivo depois do POST, não execute o script novamente: envie a saída para conciliação por GET.

## Ambiente Render auditado

A consulta somente leitura ao PostgreSQL HML via ferramenta Render foi bloqueada pela allowlist de IP do banco. Nenhuma regra de rede foi alterada e nenhuma consulta de escrita foi tentada. Portanto, este relatório não afirma ter validado diretamente a linha `BillingPayment/BillingIntent` do pagamento de origem.

O serviço `achetece-assinaturas-hml` está configurado com deploy automático desativado e branch `release/assinaturas-v1`. O último deploy observado estava `live` no commit `5f502dfcd978cb48c46dc4abaaf4e402c788dcd6`. Foram consultados somente os nomes das variáveis de ambiente; seus valores não foram lidos.

Esta homologação é executada localmente pelo script PowerShell diretamente contra a API do Mercado Pago. Não exige deploy nem mudança no serviço Render.

## Referências oficiais

- Contas de teste: https://www.mercadopago.com.br/developers/pt/docs/your-integrations/test/accounts
- Testar uma assinatura: https://www.mercadopago.com.br/developers/pt/docs/subscriptions/integration-test/payment-approval
- Criar assinatura: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/create-preapproval/post
- Obter assinatura: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/get-preapproval/get
- Buscar assinaturas: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/search-preapproval/get
- Buscar cobranças: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/authorized-payment-search/get
- Buscar pagamentos: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/search-payments/get

## Correção após bloqueio de identidade

A primeira execução local detectou que o pagamento de origem fixo retornava `payer.id` divergente; nenhum POST foi executado. A segunda tentativa pesquisou pagamentos genericamente e não localizou registros aprovados correspondentes; novamente nenhum POST foi executado.

A investigação confirmou que o pagamento anual de origem `187868512909` pertence ao comprador antigo `2564853871`, não à conta CP045 `3938808800`. O Render também mantém `ACHETECE_HML_TEST_BUYER_USER_ID=2564853871`. Não alteramos esses valores porque pertencem ao fluxo HML anterior. O script CP045 foi isolado dessa configuração compartilhada: agora solicita o e-mail diretamente do perfil da conta compradora CP045, em duas entradas ocultas, e usa esse e-mail no `payer_email` da pré-aprovação individual. O GET pós-criação deverá confirmar `payer_id=3938808800`. Nenhuma assinatura externa foi criada durante essa correção.

## Estado

Implementação do roteiro e script preparada. A homologação externa só estará concluída depois que o operador executar o script, o POST único for confirmado por GET e as consultas de faturas e pagamentos retornarem zero.
