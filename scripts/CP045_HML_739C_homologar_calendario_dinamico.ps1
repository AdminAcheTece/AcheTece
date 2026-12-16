# CP045-HML.7.39C - homologacao externa controlada do calendario dinamico
# PowerShell 5.1+ / PowerShell 7+
# Executa exatamente UM POST /preapproval, em conta vendedora TESTE.
# Nao abre init_point, nao usa cartao, nao conclui checkout, nao paga,
# nao grava dados no AcheTece/Render e nao cancela/modifica assinaturas existentes.

[CmdletBinding()]
param(
    [switch]$SelfTest
)

$ErrorActionPreference = "Stop"
$script:Client = $null

$ExpectedSellerId = "2569815840"
$ExpectedBuyerId = "3938808800"
$ExpectedSellerNickname = "TESTUSER573161591"
$ExpectedApplicationId = "4186189273589231"

# Pagamento de teste ja existente, usado SOMENTE para comprovar o e-mail
# do comprador teste. Nenhuma nova cobranca sera criada por esta consulta.

$MonthlyAmount = [decimal]37.00
$ExternalReference = "CP045-HML-7.39C-CALENDARIO-20261216-01"
$Reason = "AcheTece HML CP045 7.39C calendario dinamico"
$BackUrl = "https://achetece-assinaturas-hml.onrender.com/pagamento_pendente"
$BrazilOffset = [TimeSpan]::FromHours(-3)
$TestPayerPattern = '^(?:test_user_[a-z0-9]{4,24}|testuser[0-9]{6,15})@testuser\.com$'

function Assert-CP045 {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Get-CP045CalendarPlan {
    param(
        [Parameter(Mandatory=$true)][DateTimeOffset]$Start,
        [Parameter(Mandatory=$true)][DateTimeOffset]$Expires
    )

    Assert-CP045 ($Start.Offset -eq $BrazilOffset) "Fuso inicial diferente de America/Sao_Paulo (-03:00)."
    Assert-CP045 ($Expires.Offset -eq $BrazilOffset) "Fuso final diferente de America/Sao_Paulo (-03:00)."
    Assert-CP045 ($Expires -gt $Start) "Janela de reserva invalida."
    Assert-CP045 (($Expires - $Start) -le [TimeSpan]::FromMinutes(30)) "Janela de reserva superior a 30 minutos."

    $points = @($Start, $Expires)

    # A funcao de aniversario civil pode ter uma descontinuidade no relogio
    # quando a janela cruza meia-noite e o mes de destino exige clamp de dia.
    if ($Start.Date -ne $Expires.Date) {
        $midnight = [DateTimeOffset]::new(
            $Start.Year, $Start.Month, $Start.Day, 0, 0, 0, $BrazilOffset
        ).AddDays(1)
        $points += $midnight.AddTicks(-1)
        $points += $midnight
    }

    $minimum = $null
    foreach ($point in $points) {
        $anniversary = $point.AddMonths(6)
        if (($null -eq $minimum) -or ($anniversary.UtcDateTime -gt $minimum.UtcDateTime)) {
            $minimum = $anniversary
        }
    }

    $elapsedDays = (($minimum.UtcDateTime - $Start.UtcDateTime).TotalDays)
    $days = [int][Math]::Ceiling($elapsedDays)

    Assert-CP045 ($days -ge 1 -and $days -le 730) "Trial calculado fora do limite aceito."
    return [PSCustomObject]@{
        Start = $Start
        Expires = $Expires
        MinimumCalendarDate = $minimum
        TrialDays = $days
    }
}

function Test-CP045Calendar {
    $start = [DateTimeOffset]::Parse("2026-12-15T17:02:51-03:00")
    $expires = $start.AddMinutes(30)
    $p = Get-CP045CalendarPlan -Start $start -Expires $expires
    Assert-CP045 ($p.TrialDays -eq 183) "Caso historico: trial diferente de 183 dias."
    Assert-CP045 ($p.MinimumCalendarDate -eq [DateTimeOffset]::Parse("2027-06-15T17:32:51-03:00")) "Caso historico: data minima divergente."

    $start = [DateTimeOffset]::Parse("2027-03-30T23:59:30-03:00")
    $expires = $start.AddMinutes(30)
    $p = Get-CP045CalendarPlan -Start $start -Expires $expires
    Assert-CP045 ($p.TrialDays -eq 185) "Virada de mes: trial diferente de 185 dias."
    Assert-CP045 ($p.MinimumCalendarDate -eq [DateTimeOffset]::Parse("2027-09-30T23:59:59.9999999-03:00")) "Virada de mes: data minima divergente."

    $start = [DateTimeOffset]::Parse("2027-08-31T12:00:00-03:00")
    $expires = $start.AddMinutes(30)
    $p = Get-CP045CalendarPlan -Start $start -Expires $expires
    Assert-CP045 ($p.MinimumCalendarDate -eq [DateTimeOffset]::Parse("2028-02-29T12:30:00-03:00")) "Ano bissexto: data minima divergente."

    Write-Host "CP045_739C_POWERSHELL_CALENDAR_SELFTEST_OK" -ForegroundColor Green
}

function Invoke-MP {
    param(
        [Parameter(Mandatory=$true)][ValidateSet("GET","POST")][string]$Method,
        [Parameter(Mandatory=$true)][string]$Path,
        [hashtable]$Query = @{},
        [object]$Body = $null,
        [string]$IdempotencyKey = ""
    )

    $pairs = @()
    foreach ($key in $Query.Keys) {
        $pairs += ([Uri]::EscapeDataString([string]$key) + "=" +
                   [Uri]::EscapeDataString([string]$Query[$key]))
    }

    $uri = "https://api.mercadopago.com/" + $Path.TrimStart("/")
    if ($pairs.Count -gt 0) { $uri += "?" + ($pairs -join "&") }

    if ($Method -eq "GET") {
        $httpMethod = [System.Net.Http.HttpMethod]::Get
    } else {
        $httpMethod = [System.Net.Http.HttpMethod]::Post
    }

    $request = [System.Net.Http.HttpRequestMessage]::new($httpMethod, $uri)
    $response = $null
    try {
        if ($Method -eq "POST") {
            $json = ConvertTo-Json -InputObject $Body -Depth 10 -Compress
            $request.Content = [System.Net.Http.StringContent]::new(
                $json, [System.Text.Encoding]::UTF8, "application/json"
            )
            if ($IdempotencyKey) {
                $null = $request.Headers.TryAddWithoutValidation("X-Idempotency-Key", $IdempotencyKey)
            }
        }

        $response = $script:Client.SendAsync($request).GetAwaiter().GetResult()
        $responseText = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()

        if (-not $response.IsSuccessStatusCode) {
            throw ("Mercado Pago retornou HTTP " + [int]$response.StatusCode +
                   " em " + $Method + " /" + $Path + ". Corpo omitido.")
        }

        try {
            return ($responseText | ConvertFrom-Json -ErrorAction Stop)
        } catch {
            throw ("Resposta JSON invalida em " + $Method + " /" + $Path + ". Conteudo omitido.")
        }
    }
    finally {
        if ($response) { $response.Dispose() }
        if ($request) { $request.Dispose() }
    }
}

function Get-PreapprovalsByReference {
    param([string]$PayerId, [string]$Reference)

    $all = @()
    $offset = 0
    $limit = 100
    $total = $null

    do {
        $page = Invoke-MP -Method GET -Path "preapproval/search" -Query @{
            payer_id = $PayerId
            transaction_amount = "37"
            limit = $limit
            offset = $offset
        }

        if (($null -eq $page.paging) -or ($null -eq $page.paging.total)) {
            throw "Pesquisa de pre-aprovacoes sem paginacao verificavel."
        }

        $total = [int]$page.paging.total
        $pageResults = @($page.results)
        $all += $pageResults
        $offset += $limit

        if ($offset -ge $total) { break }
        if ($offset -ge 500) {
            throw "Pesquisa excedeu 500 registros; resultado incompleto. POST bloqueado."
        }
        if ($pageResults.Count -eq 0) {
            throw "Pesquisa nao avancou apesar de haver registros pendentes."
        }
    } while ($true)

    return @($all | Where-Object {
        [string]$_.external_reference -ceq $Reference
    })
}

function Test-SourceTestPayment {
    # Usa a fonte de identidade configurada no HML V1.9 e consulta primeiro
    # o pagamento por GET. Assim o diagnostico separa e-mail real do pagador
    # de eventual valor divergente configurado no Render.
    $panelBuyerId = Read-Host "Confirme o User ID da conta Comprador exibido no painel Mercado Pago > Contas de teste"
    Assert-CP045 ($panelBuyerId -ceq $ExpectedBuyerId) "O User ID informado no painel nao corresponde ao comprador configurado. Nenhum POST sera executado."

    $sourcePaymentId = (Read-Host "ID de ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID no Render HML").Trim()
    Assert-CP045 ($sourcePaymentId -match '^[0-9]{6,32}$') "ID do pagamento de origem invalido."

    # Somente GET; nenhum dado de pagamento e alterado.
    $payment = Invoke-MP -Method GET -Path ("v1/payments/" + $sourcePaymentId)

    Assert-CP045 ([string]$payment.id -eq $sourcePaymentId) "Pagamento de origem: ID divergente."

    # Diagnostico local nao sensivel antes das assercoes de identidade.
    # O operador compara o payer_id retornado com o User ID do painel e
    # com ACHETECE_HML_TEST_BUYER_USER_ID no Render; nenhum email e exibido.
    $actualPayerId = [string]$payment.payer.id
    Write-Host ""
    Write-Host "Diagnostico somente leitura do pagamento de origem:"
    Write-Host ("Pagamento final: " + $sourcePaymentId.Substring([Math]::Max(0,$sourcePaymentId.Length-6)))
    Write-Host ("Status aprovado: " + ([string]$payment.status -eq "approved"))
    Write-Host ("Vendedor esperado confere: " + ([string]$payment.collector_id -eq $ExpectedSellerId))
    Write-Host ("User ID do comprador retornado: " + $actualPayerId)
    Write-Host ("Comprador esperado confere: " + ($actualPayerId -eq $ExpectedBuyerId))
    Write-Host ("Moeda BRL: " + ([string]$payment.currency_id -eq "BRL"))
    Write-Host ""

    Assert-CP045 ([string]$payment.status -eq "approved") "Pagamento de origem nao esta aprovado."
    Assert-CP045 ([string]$payment.collector_id -eq $ExpectedSellerId) "Pagamento de origem: vendedor divergente."
    Assert-CP045 ($actualPayerId -eq $ExpectedBuyerId) "Pagamento de origem: comprador divergente. Compare o User ID retornado acima com ACHETECE_HML_TEST_BUYER_USER_ID no Render e com o User ID da conta Comprador no painel Mercado Pago."
    Assert-CP045 ([string]$payment.currency_id -eq "BRL") "Pagamento de origem: moeda divergente."

    $email = ([string]$payment.payer.email).Trim().ToLowerInvariant()
    Assert-CP045 ($email -match $TestPayerPattern) "O e-mail retornado pelo Mercado Pago nao corresponde aos formatos TESTUSER previstos no projeto. Nenhum POST sera executado."

    $configuredEmailSecure = Read-Host "Valor de ACHETECE_HML_MP_TEST_PAYER_EMAIL no Render HML (entrada oculta)" -AsSecureString
    $emailBstr = [IntPtr]::Zero
    $configuredEmail = $null
    try {
        $emailBstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($configuredEmailSecure)
        $configuredEmail = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($emailBstr)
    }
    finally {
        if ($emailBstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($emailBstr)
        }
        if ($configuredEmailSecure) { $configuredEmailSecure.Dispose() }
    }

    $configuredEmail = ([string]$configuredEmail).Trim().ToLowerInvariant()
    Assert-CP045 ($email -ceq $configuredEmail) "O valor de ACHETECE_HML_MP_TEST_PAYER_EMAIL no Render diverge do e-mail retornado pelo pagamento de origem."

    $reference = [string]$payment.external_reference
    Assert-CP045 ($reference -match '^achetece-v1-[0-9a-f]{32}$') "Referencia do pagamento nao corresponde ao formato de contratacao anual AcheTece."

    # Em alguns pagamentos legados de Checkout Pro, live_mode pode vir true
    # mesmo quando o comprador e TESTUSER. O codigo HML V1.9 valida a identidade
    # por payment ID + collector + buyer ID + e-mail + referencia/valor no DB.
    # Aqui registramos live_mode, mas nao o usamos isoladamente como identidade.
    $liveMode = "campo ausente"
    if ($payment.PSObject.Properties.Name -contains "live_mode") {
        $liveMode = [string]$payment.live_mode
    }

    Write-Host ""
    Write-Host "Identidade do comprador confirmada por fonte configurada no HML:"
    Write-Host ("Pagamento de origem: final " + $sourcePaymentId.Substring([Math]::Max(0,$sourcePaymentId.Length-6)))
    Write-Host ("Status: " + [string]$payment.status)
    Write-Host ("Vendedor: " + [string]$payment.collector_id)
    Write-Host ("Comprador: " + [string]$payment.payer.id)
    Write-Host ("Moeda: " + [string]$payment.currency_id)
    Write-Host ("live_mode retornado: " + $liveMode)
    Write-Host "E-mail: pagamento e Render conferem; valor oculto"
    Write-Host "Referencia: formato AcheTece validado; valor nao exibido"
    Write-Host ""

    return $email
}
function Test-CreatedPreapproval {
    param(
        [object]$Subscription,
        [string]$SubscriptionId,
        [string]$PayerEmail,
        [object]$Plan
    )

    Assert-CP045 ([string]$Subscription.id -eq $SubscriptionId) "GET da assinatura: ID divergente."
    Assert-CP045 ([string]$Subscription.status -eq "pending") "A pre-aprovacao nao permaneceu pending."
    Assert-CP045 ([string]$Subscription.collector_id -eq $ExpectedSellerId) "GET da assinatura: vendedor divergente."
    Assert-CP045 ([string]$Subscription.payer_id -eq $ExpectedBuyerId) "GET da assinatura: comprador divergente."
    Assert-CP045 ([string]$Subscription.application_id -eq $ExpectedApplicationId) "GET da assinatura: aplicacao divergente."
    Assert-CP045 ($null -eq $Subscription.preapproval_plan_id) "Foi associado um plano compartilhado."
    Assert-CP045 ([string]$Subscription.external_reference -ceq $ExternalReference) "GET da assinatura: referencia divergente."
    Assert-CP045 ([string]$Subscription.reason -ceq $Reason) "GET da assinatura: motivo divergente."

    if (($Subscription.PSObject.Properties.Name -contains "live_mode") -and ($Subscription.live_mode -eq $true)) {
        throw "GET da assinatura indicou live_mode=true. Homologacao bloqueada."
    }

    Assert-CP045 ($null -eq $Subscription.card_id) "A assinatura retornou card_id; metodo de pagamento nao esta vazio."
    Assert-CP045 ($null -eq $Subscription.payment_method_id) "A assinatura retornou payment_method_id; metodo de pagamento nao esta vazio."

    $rec = $Subscription.auto_recurring
    Assert-CP045 ($null -ne $rec) "Recorrencia ausente."
    Assert-CP045 ([int]$rec.frequency -eq 1) "Frequencia de cobranca diferente de mensal."
    Assert-CP045 ([string]$rec.frequency_type -eq "months") "Unidade de recorrencia diferente de months."
    Assert-CP045 ([string]$rec.currency_id -eq "BRL") "Moeda da recorrencia divergente."
    Assert-CP045 ([decimal]$rec.transaction_amount -eq $MonthlyAmount) "Valor mensal divergente."
    Assert-CP045 ([int]$rec.free_trial.frequency -eq $Plan.TrialDays) "Free trial divergente."
    Assert-CP045 ([string]$rec.free_trial.frequency_type -eq "days") "Unidade do free trial diferente de days."

    $offset = [int]$Subscription.first_invoice_offset
    Assert-CP045 ($offset -eq $Plan.TrialDays) "first_invoice_offset nao corresponde ao trial calculado."

    $created = [DateTimeOffset]::Parse([string]$Subscription.date_created)
    $nextPayment = [DateTimeOffset]::Parse([string]$Subscription.next_payment_date)

    Assert-CP045 ($created -ge $Plan.Start) "date_created anterior ao inicio da janela."
    Assert-CP045 ($created -le $Plan.Expires) "date_created ultrapassou a janela de reserva de 30 minutos."
    Assert-CP045 ($nextPayment -ge $Plan.MinimumCalendarDate) "next_payment_date ANTECIPA os seis meses de calendario."

    $offsetDate = $created.AddDays($offset)
    $offsetDifference = [Math]::Abs(($nextPayment.UtcDateTime - $offsetDate.UtcDateTime).TotalSeconds)
    Assert-CP045 ($offsetDifference -le 1) "next_payment_date diverge de date_created + first_invoice_offset."

    $slack = $nextPayment.UtcDateTime - $Plan.MinimumCalendarDate.UtcDateTime
    Assert-CP045 ($slack -ge [TimeSpan]::Zero) "Margem de calendario negativa."
    Assert-CP045 ($slack -le ([TimeSpan]::FromHours(24) + [TimeSpan]::FromMinutes(30) + [TimeSpan]::FromSeconds(1))) "Margem excede o limite teorico de 24h30m."

    if (($rec.PSObject.Properties.Name -contains "start_date") -and $rec.start_date) {
        $startDate = [DateTimeOffset]::Parse([string]$rec.start_date)
        Assert-CP045 ($startDate -le $nextPayment) "start_date posterior a next_payment_date."
    }

    if ($null -ne $Subscription.summarized) {
        foreach ($field in @("charged_quantity","charged_amount","pending_charge_quantity","pending_charge_amount")) {
            if ($Subscription.summarized.PSObject.Properties.Name -contains $field) {
                Assert-CP045 ([decimal]$Subscription.summarized.$field -eq [decimal]0) ("Resumo indica cobranca/pendencia em " + $field + ".")
            }
        }
    }
}

if ($SelfTest) {
    Test-CP045Calendar
    exit 0
}

$secureToken = $null
$bstr = [IntPtr]::Zero
$token = $null
$handler = $null
$createdSubscriptionId = $null
$postAttempted = $false

try {
    Write-Host ""
    Write-Host "CP045-HML.7.39C - homologacao externa controlada" -ForegroundColor Cyan
    Write-Host "Escopo: uma pre-aprovacao individual pending em conta TESTE."
    Write-Host "Nao sera aberto init_point, checkout ou formulario de cartao."
    Write-Host "Nao havera pagamento, alteracao de banco, deploy ou cancelamento."
    Write-Host ""
    Write-Host "Use o Access Token das CREDENCIAIS DE PRODUCAO da aplicacao AcheTece Staging," -ForegroundColor Yellow
    Write-Host "dentro da CONTA VENDEDORA DE TESTE. Nao use o token da conta real."
    Write-Host "O token sera solicitado de forma oculta e nao sera impresso ou salvo."
    $secureToken = Read-Host "Access Token da conta vendedora de TESTE" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    Assert-CP045 (-not [string]::IsNullOrWhiteSpace($token)) "Token vazio. Nenhuma chamada executada."

    Add-Type -AssemblyName System.Net.Http -ErrorAction Stop
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $script:Client = [System.Net.Http.HttpClient]::new($handler)
    $script:Client.Timeout = [TimeSpan]::FromSeconds(25)
    $script:Client.DefaultRequestHeaders.Authorization =
        [System.Net.Http.Headers.AuthenticationHeaderValue]::new("Bearer", $token)
    $script:Client.DefaultRequestHeaders.Accept.ParseAdd("application/json")

    # 1. Confirma vendedor TESTUSER antes de qualquer POST.
    $seller = Invoke-MP -Method GET -Path "users/me"
    $sellerTags = @($seller.tags)
    $isTestSeller = (($sellerTags -contains "test_user") -or ([string]$seller.user_type -eq "test_user"))

    Assert-CP045 ([string]$seller.id -eq $ExpectedSellerId) "Token pertence a vendedor diferente do esperado."
    Assert-CP045 ([string]$seller.site_id -eq "MLB") "Conta vendedora nao pertence ao site brasileiro MLB."
    Assert-CP045 $isTestSeller "Conta autenticada nao foi identificada como test_user."
    Assert-CP045 ([string]$seller.nickname -eq $ExpectedSellerNickname) "Apelido da conta vendedora divergente."

    # 2. Confirma o comprador TESTUSER a partir de pagamento aprovado anterior.
    $payerEmail = Test-SourceTestPayment

    # 3. Pesquisa completa antes do POST: evita criar duas vezes a mesma referencia.
    $existing = @(Get-PreapprovalsByReference -PayerId $ExpectedBuyerId -Reference $ExternalReference)
    Assert-CP045 ($existing.Count -eq 0) "Ja existe pre-aprovacao com a referencia desta homologacao. Nenhum POST sera executado."

    # 4. Abre a janela de reserva imediatamente antes da unica chamada POST.
    $reservationStart = [DateTimeOffset]::UtcNow.ToOffset($BrazilOffset)
    $reservationExpires = $reservationStart.AddMinutes(30)
    $plan = Get-CP045CalendarPlan -Start $reservationStart -Expires $reservationExpires

    Write-Host ""
    Write-Host ("Vendedor TESTUSER validado: " + $ExpectedSellerId)
    Write-Host ("Comprador TESTUSER validado: " + $ExpectedBuyerId)
    Write-Host ("Aplicacao esperada: " + $ExpectedApplicationId)
    Write-Host ("Inicio da janela: " + $plan.Start.ToString("o"))
    Write-Host ("Fim da janela: " + $plan.Expires.ToString("o"))
    Write-Host ("Minimo de seis meses: " + $plan.MinimumCalendarDate.ToString("o"))
    Write-Host ("Free trial calculado: " + $plan.TrialDays + " dias")
    Write-Host ("Mensalidade configurada: R$ 37,00")
    Write-Host "Cartao: ausente | Checkout: nao sera aberto | Pagamento: nao sera realizado"
    Write-Host ""

    $confirmation = Read-Host 'Para autorizar o unico POST de teste, digite exatamente CRIAR PRE-APROVACAO PENDENTE'
    Assert-CP045 ($confirmation -ceq "CRIAR PRE-APROVACAO PENDENTE") "Confirmacao nao corresponde. Nenhum POST executado."

    # 5. UNICO POST. Sem card_token_id, account_money, plano ou start_date.
    $payload = @{
        reason = $Reason
        external_reference = $ExternalReference
        payer_email = $payerEmail
        auto_recurring = @{
            frequency = 1
            frequency_type = "months"
            transaction_amount = $MonthlyAmount
            currency_id = "BRL"
            free_trial = @{
                frequency = $plan.TrialDays
                frequency_type = "days"
            }
        }
        back_url = $BackUrl
        status = "pending"
    }

    $postAttempted = $true
    try {
        $created = Invoke-MP -Method POST -Path "preapproval" -Body $payload -IdempotencyKey $ExternalReference
        $createdSubscriptionId = [string]$created.id
    } catch {
        # A resposta de POST pode se perder apos a criacao. Fazer somente GET
        # pela referencia; jamais repetir automaticamente o POST.
        $postError = $_.Exception.Message
        try {
            $recovered = @(Get-PreapprovalsByReference -PayerId $ExpectedBuyerId -Reference $ExternalReference)
            if ($recovered.Count -eq 1) {
                $createdSubscriptionId = [string]$recovered[0].id
                Write-Warning "POST sem resposta conclusiva; pre-aprovacao localizada por GET. O POST nao sera repetido."
            } else {
                throw ("POST foi tentado, mas o resultado e inconclusivo (" + $postError +
                       "). Nao execute novamente. E necessaria conciliacao manual por GET.")
            }
        } catch {
            throw ("POST foi tentado, mas nao foi possivel confirmar o resultado por GET. " +
                   "Nao execute novamente. Motivo tecnico: " + $_.Exception.Message)
        }
    }

    Assert-CP045 (-not [string]::IsNullOrWhiteSpace($createdSubscriptionId)) "POST nao retornou ID e nenhuma pre-aprovacao pode ser localizada por GET."

    # 6. GET da assinatura recem-criada. Nunca ler/imprimir init_point.
    $subscription = Invoke-MP -Method GET -Path ("preapproval/" + [Uri]::EscapeDataString($createdSubscriptionId))
    Test-CreatedPreapproval -Subscription $subscription -SubscriptionId $createdSubscriptionId -PayerEmail $payerEmail -Plan $plan

    # 7. GET completo das faturas da assinatura.
    $invoices = Invoke-MP -Method GET -Path "authorized_payments/search" -Query @{
        preapproval_id = $createdSubscriptionId
        limit = 15
        offset = 0
    }
    Assert-CP045 (($null -ne $invoices.paging) -and ($null -ne $invoices.paging.total)) "Pesquisa de faturas sem paginacao verificavel."
    Assert-CP045 ([int]$invoices.paging.total -eq 0) "A API retornou faturas para a nova pre-aprovacao."
    Assert-CP045 (@($invoices.results).Count -eq 0) "A API retornou registros de faturas."

    # 8. GET por external_reference para confirmar que nao ha pagamento.
    $payments = Invoke-MP -Method GET -Path "v1/payments/search" -Query @{
        external_reference = $ExternalReference
        sort = "date_created"
        criteria = "desc"
        limit = 20
        offset = 0
    }
    Assert-CP045 (($null -ne $payments.paging) -and ($null -ne $payments.paging.total)) "Pesquisa de pagamentos sem paginacao verificavel."
    Assert-CP045 ([int]$payments.paging.total -eq 0) "A API retornou pagamentos vinculados a referencia de teste."
    Assert-CP045 (@($payments.results).Count -eq 0) "A API retornou registros de pagamentos."

    Write-Host ""
    Write-Host "CP045-HML.7.39C - HOMOLOGACAO EXTERNA APROVADA" -ForegroundColor Green
    Write-Host ("Preapproval ID: " + $createdSubscriptionId)
    Write-Host ("External reference: " + $ExternalReference)
    Write-Host ("Status: " + [string]$subscription.status)
    Write-Host ("Free trial: " + $plan.TrialDays + " days")
    Write-Host ("First invoice offset: " + [string]$subscription.first_invoice_offset + " days")
    Write-Host ("Data minima de calendario: " + $plan.MinimumCalendarDate.ToString("o"))
    Write-Host ("Proxima cobranca retornada: " + [string]$subscription.next_payment_date)
    Write-Host "Metodo de pagamento/cartao: ausente"
    Write-Host "Faturas: 0 | Pagamentos: 0"
    Write-Host "init_point: nao exibido, nao aberto e nao compartilhado"
    Write-Host "Checkout: nao iniciado | Banco AcheTece: nao alterado | Render: nao alterado"
    Write-Host "A pre-aprovacao permanecera pending para inspecao. Nao a autorize no checkout."
}
catch {
    Write-Host ""
    Write-Host ("CP045-HML.7.39C - BLOQUEIO/RESULTADO INCONCLUSIVO: " + $_.Exception.Message) -ForegroundColor Yellow
    if ($createdSubscriptionId) {
        Write-Host ("Pre-aprovacao localizada/criada; ID para conciliacao GET: " + $createdSubscriptionId)
        Write-Host "Nao execute o script novamente e nao abra checkout. Preserve o ID para investigacao."
    } elseif ($postAttempted) {
        Write-Host "O POST foi tentado. Nao execute novamente ate conciliar a referencia por GET."
    } else {
        Write-Host "Nenhum POST foi executado."
    }
}
finally {
    if ($script:Client) { $script:Client.Dispose() }
    if ($handler) { $handler.Dispose() }
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    if ($secureToken) { $secureToken.Dispose() }
    $token = $null
    $payerEmail = $null
    $script:Client = $null
}