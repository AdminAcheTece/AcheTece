# CP045-HML.7.39C — Homologação externa controlada do calendário dinâmico

## Objetivo

Comprovar no Mercado Pago, por meio de exatamente uma nova pré-aprovação individual em conta vendedora TESTUSER, se o provedor respeita o trial dinâmico em dias calculado pela regra civil da CP045-HML.7.39B.

## Limites autorizados desta execução

- Uma única chamada `POST /preapproval` para criar uma pré-aprovação individual.
- Status inicial obrigatório: `pending`.
- Mensalidade: R$ 37,00, BRL.
- Trial: calculado dinamicamente em dias; nunca fixado manualmente em 180 ou 182.
- Comprador: conta de teste já identificada por um pagamento aprovado anterior.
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
- Comprador: `3938808800`.
- Aplicação esperada na pré-aprovação: `3925551359470237`.
- A evidência 7.39A.1 identificou o comprador de teste `3938808800` e o vendedor `2569815840`.
- A versão inicial do roteiro apontava para um pagamento de origem fixo que retornou um pagador diferente do comprador comprovado; a execução foi interrompida antes do POST.
- Correção: o script agora pesquisa pagamentos por `payer.id=3938808800` e `collector.id=2569815840`, com paginação, e só aceita registros `approved`, BRL, `live_mode=false` e e-mail no padrão TESTUSER.

O script exige uma única identidade de e-mail consistente entre os pagamentos aprovados encontrados. O e-mail permanece apenas em memória e nunca é impresso. Nenhum pagamento novo é criado por essa pesquisa.

Se a busca não retornar registros completos e consistentes, o script para antes do POST.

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
3. pesquisa as pré-aprovações do comprador em `GET /preapproval/search`, com paginação;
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
6. Confira os dados calculados e digite exatamente `CRIAR PRE-APROVACAO PENDENTE` para autorizar o único POST.
7. Envie o resultado final do console, incluindo o ID da pré-aprovação, mas sem token, e-mail do pagador ou link de checkout.

Se houver bloqueio antes do POST, nenhum registro novo será criado. Se houver resultado inconclusivo depois do POST, não execute o script novamente: envie a saída para conciliação por GET.

## Ambiente Render auditado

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

Na primeira execução local, a validação do vendedor foi aprovada, mas o GET do pagamento de origem fixo retornou `payer.id` diferente de `3938808800`. O script interrompeu antes do POST; portanto, nenhuma pré-aprovação nova foi criada. O ID do pagamento fixo foi removido e substituído por pesquisa somente GET, filtrada pelas identidades de comprador e vendedor já comprovadas na 7.39A.1.

## Estado

Implementação do roteiro e script preparada. A homologação externa só estará concluída depois que o operador executar o script, o POST único for confirmado por GET e as consultas de faturas e pagamentos retornarem zero.
