# CP045-HML.7.39C — homologação externa controlada do calendário dinâmico
# PowerShell 5.1+ / PowerShell 7+
# Executa exatamente UM POST /preapproval, em conta vendedora TESTE.
# Não abre init_point, não usa cartão, não conclui checkout, não paga,
# não grava dados no AcheTece/Render e não cancela/modifica assinaturas existentes.

[CmdletBinding()]
param(
    [switch]$SelfTest
)

$ErrorActionPreference = "Stop"
$script:Client = $null

$ExpectedSellerId = "2569815840"
$ExpectedBuyerId = "3938808800"
$ExpectedSellerNickname = "TESTUSER573161591"
$ExpectedApplicationId = "3925551359470237"

# Pagamento de teste já existente, usado SOMENTE para comprovar o e-mail
# do comprador teste. Nenhuma nova cobrança será criada por esta consulta.
$SourcePaymentId = "188079970805"
$SourcePaymentReference = "achetece-v1-fd0f21b7bf304a7c9e17800886b3ca91"
$SourcePaymentAmount = [decimal]47.00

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
    Assert-CP045 ($Expires -gt $Start) "Janela de reserva inválida."
    Assert-CP045 (($Expires - $Start) -le [TimeSpan]::FromMinutes(30)) "Janela de reserva superior a 30 minutos."

    $points = @($Start, $Expires)

    # A função de aniversário civil pode ter uma descontinuidade no relógio
    # quando a janela cruza meia-noite e o mês de destino exige clamp de dia.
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
    Assert-CP045 ($p.TrialDays -eq 183) "Caso histórico: trial diferente de 183 dias."
    Assert-CP045 ($p.MinimumCalendarDate -eq [DateTimeOffset]::Parse("2027-06-15T17:32:51-03:00")) "Caso histórico: data mínima divergente."

    $start = [DateTimeOffset]::Parse("2027-03-30T23:59:30-03:00")
    $expires = $start.AddMinutes(30)
    $p = Get-CP045CalendarPlan -Start $start -Expires $expires
    Assert-CP045 ($p.TrialDays -eq 185) "Virada de mês: trial diferente de 185 dias."
    Assert-CP045 ($p.MinimumCalendarDate -eq [DateTimeOffset]::Parse("2027-09-30T23:59:59.9999999-03:00")) "Virada de mês: data mínima divergente."

    $start = [DateTimeOffset]::Parse("2027-08-31T12:00:00-03:00")
    $expires = $start.AddMinutes(30)
    $p = Get-CP045CalendarPlan -Start $start -Expires $expires
    Assert-CP045 ($p.MinimumCalendarDate -eq [DateTimeOffset]::Parse("2028-02-29T12:30:00-03:00")) "Ano bissexto: data mínima divergente."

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
            throw ("Resposta JSON inválida em " + $Method + " /" + $Path + ". Conteúdo omitido.")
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
            throw "Pesquisa de pré-aprovações sem paginação verificável."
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
            throw "Pesquisa não avançou apesar de haver registros pendentes."
        }
    } while ($true)

    return @($all | Where-Object {
        [string]$_.external_reference -ceq $Reference
    })
}

function Test-SourceTestPayment {
    $payment = Invoke-MP -Method GET -Path ("v1/payments/" + $SourcePaymentId)

    Assert-CP045 ([string]$payment.id -eq $SourcePaymentId) "Pagamento de origem: ID divergente."
    Assert-CP045 ([string]$payment.status -eq "approved") "Pagamento de origem não está aprovado."
    Assert-CP045 ([string]$payment.collector_id -eq $ExpectedSellerId) "Pagamento de origem: vendedor divergente."
    Assert-CP045 ([string]$payment.payer.id -eq $ExpectedBuyerId) "Pagamento de origem: comprador divergente."
    Assert-CP045 ([string]$payment.currency_id -eq "BRL") "Pagamento de origem: moeda divergente."
    Assert-CP045 ([decimal]$payment.transaction_amount -eq $SourcePaymentAmount) "Pagamento de origem: valor divergente."
    Assert-CP045 ([string]$payment.external_reference -ceq $SourcePaymentReference) "Pagamento de origem: referência divergente."

    $email = ([string]$payment.payer.email).Trim().ToLowerInvariant()
    Assert-CP045 ($email -match $TestPayerPattern) "Pagamento de origem não contém e-mail reconhecido de comprador TESTUSER."

    # O e-mail é devolvido apenas em memória para a criação; nunca é impresso.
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
    Assert-CP045 ([string]$Subscription.status -eq "pending") "A pré-aprovação não permaneceu pending."
    Assert-CP045 ([string]$Subscription.collector_id -eq $ExpectedSellerId) "GET da assinatura: vendedor divergente."
    Assert-CP045 ([string]$Subscription.payer_id -eq $ExpectedBuyerId) "GET da assinatura: comprador divergente."
    Assert-CP045 ([string]$Subscription.application_id -eq $ExpectedApplicationId) "GET da assinatura: aplicação divergente."
    Assert-CP045 ($null -eq $Subscription.preapproval_plan_id) "Foi associado um plano compartilhado."
    Assert-CP045 ([string]$Subscription.external_reference -ceq $ExternalReference) "GET da assinatura: referência divergente."
    Assert-CP045 ([string]$Subscription.reason -ceq $Reason) "GET da assinatura: motivo divergente."

    if (($Subscription.PSObject.Properties.Name -contains "live_mode") -and ($Subscription.live_mode -eq $true)) {
        throw "GET da assinatura indicou live_mode=true. Homologação bloqueada."
    }

    Assert-CP045 ($null -eq $Subscription.card_id) "A assinatura retornou card_id; método de pagamento não está vazio."
    Assert-CP045 ($null -eq $Subscription.payment_method_id) "A assinatura retornou payment_method_id; método de pagamento não está vazio."

    $rec = $Subscription.auto_recurring
    Assert-CP045 ($null -ne $rec) "Recorrência ausente."
    Assert-CP045 ([int]$rec.frequency -eq 1) "Frequência de cobrança diferente de mensal."
    Assert-CP045 ([string]$rec.frequency_type -eq "months") "Unidade de recorrência diferente de months."
    Assert-CP045 ([string]$rec.currency_id -eq "BRL") "Moeda da recorrência divergente."
    Assert-CP045 ([decimal]$rec.transaction_amount -eq $MonthlyAmount) "Valor mensal divergente."
    Assert-CP045 ([int]$rec.free_trial.frequency -eq $Plan.TrialDays) "Free trial divergente."
    Assert-CP045 ([string]$rec.free_trial.frequency_type -eq "days") "Unidade do free trial diferente de days."

    $offset = [int]$Subscription.first_invoice_offset
    Assert-CP045 ($offset -eq $Plan.TrialDays) "first_invoice_offset não corresponde ao trial calculado."

    $created = [DateTimeOffset]::Parse([string]$Subscription.date_created)
    $nextPayment = [DateTimeOffset]::Parse([string]$Subscription.next_payment_date)

    Assert-CP045 ($created -ge $Plan.Start) "date_created anterior ao início da janela."
    Assert-CP045 ($created -le $Plan.Expires) "date_created ultrapassou a janela de reserva de 30 minutos."
    Assert-CP045 ($nextPayment -ge $Plan.MinimumCalendarDate) "next_payment_date ANTECIPA os seis meses de calendário."

    $offsetDate = $created.AddDays($offset)
    $offsetDifference = [Math]::Abs(($nextPayment.UtcDateTime - $offsetDate.UtcDateTime).TotalSeconds)
    Assert-CP045 ($offsetDifference -le 1) "next_payment_date diverge de date_created + first_invoice_offset."

    $slack = $nextPayment.UtcDateTime - $Plan.MinimumCalendarDate.UtcDateTime
    Assert-CP045 ($slack -ge [TimeSpan]::Zero) "Margem de calendário negativa."
    Assert-CP045 ($slack -le ([TimeSpan]::FromHours(24) + [TimeSpan]::FromMinutes(30) + [TimeSpan]::FromSeconds(1))) "Margem excede o limite teórico de 24h30m."

    if (($rec.PSObject.Properties.Name -contains "start_date") -and $rec.start_date) {
        $startDate = [DateTimeOffset]::Parse([string]$rec.start_date)
        Assert-CP045 ($startDate -le $nextPayment) "start_date posterior a next_payment_date."
    }

    if ($null -ne $Subscription.summarized) {
        foreach ($field in @("charged_quantity","charged_amount","pending_charge_quantity","pending_charge_amount")) {
            if ($Subscription.summarized.PSObject.Properties.Name -contains $field) {
                Assert-CP045 ([decimal]$Subscription.summarized.$field -eq [decimal]0) ("Resumo indica cobrança/pendência em " + $field + ".")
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
    Write-Host "CP045-HML.7.39C — homologação externa controlada" -ForegroundColor Cyan
    Write-Host "Escopo: uma pré-aprovação individual pending em conta TESTE."
    Write-Host "Não será aberto init_point, checkout ou formulário de cartão."
    Write-Host "Não haverá pagamento, alteração de banco, deploy ou cancelamento."
    Write-Host ""
    Write-Host "Use o Access Token das CREDENCIAIS DE PRODUÇÃO da aplicação AcheTece Staging," -ForegroundColor Yellow
    Write-Host "dentro da CONTA VENDEDORA DE TESTE. Não use o token da conta real."
    Write-Host "O token será solicitado de forma oculta e não será impresso ou salvo."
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
    Assert-CP045 ([string]$seller.site_id -eq "MLB") "Conta vendedora não pertence ao site brasileiro MLB."
    Assert-CP045 $isTestSeller "Conta autenticada não foi identificada como test_user."
    Assert-CP045 ([string]$seller.nickname -eq $ExpectedSellerNickname) "Apelido da conta vendedora divergente."

    # 2. Confirma o comprador TESTUSER a partir de pagamento aprovado anterior.
    $payerEmail = Test-SourceTestPayment

    # 3. Pesquisa completa antes do POST: evita criar duas vezes a mesma referência.
    $existing = @(Get-PreapprovalsByReference -PayerId $ExpectedBuyerId -Reference $ExternalReference)
    Assert-CP045 ($existing.Count -eq 0) "Já existe pré-aprovação com a referência desta homologação. Nenhum POST será executado."

    # 4. Abre a janela de reserva imediatamente antes da única chamada POST.
    $reservationStart = [DateTimeOffset]::UtcNow.ToOffset($BrazilOffset)
    $reservationExpires = $reservationStart.AddMinutes(30)
    $plan = Get-CP045CalendarPlan -Start $reservationStart -Expires $reservationExpires

    Write-Host ""
    Write-Host ("Vendedor TESTUSER validado: " + $ExpectedSellerId)
    Write-Host ("Comprador TESTUSER validado: " + $ExpectedBuyerId)
    Write-Host ("Aplicação esperada: " + $ExpectedApplicationId)
    Write-Host ("Início da janela: " + $plan.Start.ToString("o"))
    Write-Host ("Fim da janela: " + $plan.Expires.ToString("o"))
    Write-Host ("Mínimo de seis meses: " + $plan.MinimumCalendarDate.ToString("o"))
    Write-Host ("Free trial calculado: " + $plan.TrialDays + " dias")
    Write-Host ("Mensalidade configurada: R$ 37,00")
    Write-Host "Cartão: ausente | Checkout: não será aberto | Pagamento: não será realizado"
    Write-Host ""

    $confirmation = Read-Host 'Para autorizar o único POST de teste, digite exatamente CRIAR PRE-APROVACAO PENDENTE'
    Assert-CP045 ($confirmation -ceq "CRIAR PRE-APROVACAO PENDENTE") "Confirmação não corresponde. Nenhum POST executado."

    # 5. ÚNICO POST. Sem card_token_id, account_money, plano ou start_date.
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
        # A resposta de POST pode se perder após a criação. Fazer somente GET
        # pela referência; jamais repetir automaticamente o POST.
        $postError = $_.Exception.Message
        try {
            $recovered = @(Get-PreapprovalsByReference -PayerId $ExpectedBuyerId -Reference $ExternalReference)
            if ($recovered.Count -eq 1) {
                $createdSubscriptionId = [string]$recovered[0].id
                Write-Warning "POST sem resposta conclusiva; pré-aprovação localizada por GET. O POST não será repetido."
            } else {
                throw ("POST foi tentado, mas o resultado é inconclusivo (" + $postError +
                       "). Não execute novamente. É necessária conciliação manual por GET.")
            }
        } catch {
            throw ("POST foi tentado, mas não foi possível confirmar o resultado por GET. " +
                   "Não execute novamente. Motivo técnico: " + $_.Exception.Message)
        }
    }

    Assert-CP045 (-not [string]::IsNullOrWhiteSpace($createdSubscriptionId)) "POST não retornou ID e nenhuma pré-aprovação pôde ser localizada por GET."

    # 6. GET da assinatura recém-criada. Nunca ler/imprimir init_point.
    $subscription = Invoke-MP -Method GET -Path ("preapproval/" + [Uri]::EscapeDataString($createdSubscriptionId))
    Test-CreatedPreapproval -Subscription $subscription -SubscriptionId $createdSubscriptionId -PayerEmail $payerEmail -Plan $plan

    # 7. GET completo das faturas da assinatura.
    $invoices = Invoke-MP -Method GET -Path "authorized_payments/search" -Query @{
        preapproval_id = $createdSubscriptionId
        limit = 15
        offset = 0
    }
    Assert-CP045 (($null -ne $invoices.paging) -and ($null -ne $invoices.paging.total)) "Pesquisa de faturas sem paginação verificável."
    Assert-CP045 ([int]$invoices.paging.total -eq 0) "A API retornou faturas para a nova pré-aprovação."
    Assert-CP045 (@($invoices.results).Count -eq 0) "A API retornou registros de faturas."

    # 8. GET por external_reference para confirmar que não há pagamento.
    $payments = Invoke-MP -Method GET -Path "v1/payments/search" -Query @{
        external_reference = $ExternalReference
        sort = "date_created"
        criteria = "desc"
        limit = 20
        offset = 0
    }
    Assert-CP045 (($null -ne $payments.paging) -and ($null -ne $payments.paging.total)) "Pesquisa de pagamentos sem paginação verificável."
    Assert-CP045 ([int]$payments.paging.total -eq 0) "A API retornou pagamentos vinculados à referência de teste."
    Assert-CP045 (@($payments.results).Count -eq 0) "A API retornou registros de pagamentos."

    Write-Host ""
    Write-Host "CP045-HML.7.39C — HOMOLOGAÇÃO EXTERNA APROVADA" -ForegroundColor Green
    Write-Host ("Preapproval ID: " + $createdSubscriptionId)
    Write-Host ("External reference: " + $ExternalReference)
    Write-Host ("Status: " + [string]$subscription.status)
    Write-Host ("Free trial: " + $plan.TrialDays + " days")
    Write-Host ("First invoice offset: " + [string]$subscription.first_invoice_offset + " days")
    Write-Host ("Data mínima de calendário: " + $plan.MinimumCalendarDate.ToString("o"))
    Write-Host ("Próxima cobrança retornada: " + [string]$subscription.next_payment_date)
    Write-Host "Método de pagamento/cartão: ausente"
    Write-Host "Faturas: 0 | Pagamentos: 0"
    Write-Host "init_point: não exibido, não aberto e não compartilhado"
    Write-Host "Checkout: não iniciado | Banco AcheTece: não alterado | Render: não alterado"
    Write-Host "A pré-aprovação permanecerá pending para inspeção. Não a autorize no checkout."
}
catch {
    Write-Host ""
    Write-Host ("CP045-HML.7.39C — BLOQUEIO/RESULTADO INCONCLUSIVO: " + $_.Exception.Message) -ForegroundColor Yellow
    if ($createdSubscriptionId) {
        Write-Host ("Pré-aprovação localizada/criada; ID para conciliação GET: " + $createdSubscriptionId)
        Write-Host "Não execute o script novamente e não abra checkout. Preserve o ID para investigação."
    } elseif ($postAttempted) {
        Write-Host "O POST foi tentado. Não execute novamente até conciliar a referência por GET."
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