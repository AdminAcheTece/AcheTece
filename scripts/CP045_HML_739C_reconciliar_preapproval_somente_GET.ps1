# CP045-HML.7.39C - conciliacao da pre-aprovacao existente
# SOMENTE GET. Nao cria, altera, pausa, cancela ou paga assinaturas.
# PowerShell 5.1+ / PowerShell 7+
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$script:Client = $null

$ExpectedSellerId = "2569815840"
$ExpectedBuyerId = "3938808800"
$ExpectedSellerNickname = "TESTUSER573161591"
$ExpectedApplicationId = "4186189273589231"
$PreapprovalId = "87b7b780687047b0b4c38fcd6f62b351"
$ExternalReference = "CP045-HML-7.39C-CALENDARIO-20261216-01"
$ExpectedAmount = [decimal]37.00
$ExpectedTrialDays = 183
$ReservationStart = [DateTimeOffset]::Parse("2026-12-16T11:13:40.1043925-03:00")
$ReservationExpires = [DateTimeOffset]::Parse("2026-12-16T11:43:40.1043925-03:00")
$MinimumCalendarDate = [DateTimeOffset]::Parse("2027-06-16T11:43:40.1043925-03:00")

function Assert-CP045ReadOnly {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Invoke-MPGet {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [hashtable]$Query = @{}
    )

    $pairs = @()
    foreach ($key in $Query.Keys) {
        $pairs += ([Uri]::EscapeDataString([string]$key) + "=" +
                   [Uri]::EscapeDataString([string]$Query[$key]))
    }

    $uri = "https://api.mercadopago.com/" + $Path.TrimStart("/")
    if ($pairs.Count -gt 0) { $uri += "?" + ($pairs -join "&") }

    $request = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Get, $uri)
    $response = $null
    try {
        $response = $script:Client.SendAsync($request).GetAwaiter().GetResult()
        $responseText = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        if (-not $response.IsSuccessStatusCode) {
            throw ("Mercado Pago retornou HTTP " + [int]$response.StatusCode +
                   " em GET /" + $Path + ". Corpo omitido.")
        }
        try {
            return ($responseText | ConvertFrom-Json -ErrorAction Stop)
        } catch {
            throw ("Resposta JSON invalida em GET /" + $Path + ". Conteudo omitido.")
        }
    }
    finally {
        if ($response) { $response.Dispose() }
        if ($request) { $request.Dispose() }
    }
}

function Get-MPAllPages {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][hashtable]$Query,
        [Parameter(Mandatory=$true)][int]$Limit
    )

    $all = @()
    $offset = 0
    $total = $null
    do {
        $pageQuery = @{}
        foreach ($key in $Query.Keys) { $pageQuery[$key] = $Query[$key] }
        $pageQuery["limit"] = $Limit
        $pageQuery["offset"] = $offset

        $page = Invoke-MPGet -Path $Path -Query $pageQuery
        Assert-CP045ReadOnly ($null -ne $page.paging -and $null -ne $page.paging.total) ("Paginacao nao verificavel em GET /" + $Path)
        $total = [int]$page.paging.total
        $items = @($page.results)
        $all += $items
        $offset += $Limit

        if ($offset -lt $total -and $items.Count -eq 0) {
            throw ("Paginacao nao avancou em GET /" + $Path)
        }
        if ($offset -ge 500 -and $offset -lt $total) {
            throw ("Pesquisa excedeu 500 registros em GET /" + $Path + "; resultado incompleto.")
        }
    } while ($offset -lt $total)

    return [PSCustomObject]@{
        Total = $total
        Count = $all.Count
        Complete = ($all.Count -eq $total)
        Results = @($all)
    }
}

$secureToken = $null
$bstr = [IntPtr]::Zero
$token = $null
$handler = $null

try {
    Write-Host ""
    Write-Host "CP045-HML.7.39C - CONCILIACAO SOMENTE GET" -ForegroundColor Cyan
    Write-Host ("Pre-aprovacao alvo: " + $PreapprovalId)
    Write-Host "Este script executa exclusivamente GET. Nenhum POST/PUT/DELETE."
    Write-Host "Nao imprime token, e-mail, init_point ou dados de cartao."
    Write-Host ""

    $secureToken = Read-Host "Access Token da conta vendedora TESTUSER (entrada oculta)" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    Assert-CP045ReadOnly (-not [string]::IsNullOrWhiteSpace($token)) "Token vazio; nenhuma consulta executada."

    Add-Type -AssemblyName System.Net.Http -ErrorAction Stop
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $script:Client = [System.Net.Http.HttpClient]::new($handler)
    $script:Client.Timeout = [TimeSpan]::FromSeconds(25)
    $script:Client.DefaultRequestHeaders.Authorization =
        [System.Net.Http.Headers.AuthenticationHeaderValue]::new("Bearer", $token)
    $script:Client.DefaultRequestHeaders.Accept.ParseAdd("application/json")

    $seller = Invoke-MPGet -Path "users/me"
    $sellerTags = @($seller.tags)
    $isTestSeller = (($sellerTags -contains "test_user") -or ([string]$seller.user_type -eq "test_user"))
    Assert-CP045ReadOnly ([string]$seller.id -eq $ExpectedSellerId) "Token nao pertence ao vendedor TESTUSER esperado."
    Assert-CP045ReadOnly ([string]$seller.site_id -eq "MLB") "Vendedor nao pertence ao site MLB."
    Assert-CP045ReadOnly $isTestSeller "Conta autenticada nao foi identificada como test_user."
    Assert-CP045ReadOnly ([string]$seller.nickname -eq $ExpectedSellerNickname) "Apelido do vendedor divergente."

    $subscription = Invoke-MPGet -Path ("preapproval/" + [Uri]::EscapeDataString($PreapprovalId))
    $rec = $subscription.auto_recurring
    $trial = $null
    if ($null -ne $rec) { $trial = $rec.free_trial }

    $liveMode = "campo ausente"
    if ($subscription.PSObject.Properties.Name -contains "live_mode") {
        $liveMode = [string]$subscription.live_mode
    }

    $payerEmailPresent = $subscription.PSObject.Properties.Name -contains "payer_email"
    $payerIdMatches = ([string]$subscription.payer_id -eq $ExpectedBuyerId)
    $sellerIdMatches = ([string]$subscription.collector_id -eq $ExpectedSellerId)
    $appIdMatches = ([string]$subscription.application_id -eq $ExpectedApplicationId)
    $idMatches = ([string]$subscription.id -eq $PreapprovalId)
    $referenceMatches = ([string]$subscription.external_reference -ceq $ExternalReference)
    $statusPending = ([string]$subscription.status -eq "pending")
    $noSharedPlan = ($null -eq $subscription.preapproval_plan_id)
    $noCard = ($null -eq $subscription.card_id)
    $noPaymentMethod = ($null -eq $subscription.payment_method_id)
    $frequencyMatches = ($null -ne $rec -and [int]$rec.frequency -eq 1 -and [string]$rec.frequency_type -eq "months")
    $amountMatches = ($null -ne $rec -and [decimal]$rec.transaction_amount -eq $ExpectedAmount -and [string]$rec.currency_id -eq "BRL")
    $trialMatches = ($null -ne $trial -and [int]$trial.frequency -eq $ExpectedTrialDays -and [string]$trial.frequency_type -eq "days")
    $offsetMatches = ([int]$subscription.first_invoice_offset -eq $ExpectedTrialDays)

    $dateCreatedValid = $false
    $nextPaymentValid = $false
    $offsetDateValid = $false
    try {
        $dateCreated = [DateTimeOffset]::Parse([string]$subscription.date_created)
        $nextPayment = [DateTimeOffset]::Parse([string]$subscription.next_payment_date)
        $dateCreatedValid = ($dateCreated -ge $ReservationStart -and $dateCreated -le $ReservationExpires)
        $nextPaymentValid = ($nextPayment -ge $MinimumCalendarDate)
        $expectedNextPayment = $dateCreated.AddDays($ExpectedTrialDays)
        $offsetDateValid = ([Math]::Abs(($nextPayment.UtcDateTime - $expectedNextPayment.UtcDateTime).TotalSeconds) -le 1)
    } catch {
        $dateCreatedValid = $false
        $nextPaymentValid = $false
        $offsetDateValid = $false
    }

    $invoices = Get-MPAllPages -Path "authorized_payments/search" -Query @{ preapproval_id = $PreapprovalId } -Limit 15
    $payments = Get-MPAllPages -Path "v1/payments/search" -Query @{
        external_reference = $ExternalReference
        sort = "date_created"
        criteria = "desc"
    } -Limit 20

    Write-Host ""
    Write-Host "RESULTADO DA CONCILIACAO (valores sensiveis omitidos)" -ForegroundColor Cyan
    Write-Host ("Vendedor TESTUSER: " + $isTestSeller)
    Write-Host ("ID da pre-aprovacao confere: " + $idMatches)
    Write-Host ("Status pending: " + $statusPending)
    Write-Host ("Payer ID confere com comprador CP045 3938808800: " + $payerIdMatches)
    Write-Host ("Collector ID confere: " + $sellerIdMatches)
    Write-Host ("Application ID retornado pelo Mercado Pago: " + [string]$subscription.application_id)
    Write-Host ("Application ID esperado no script: " + $ExpectedApplicationId)
    Write-Host ("Application ID confere: " + $appIdMatches)
    Write-Host ("Referencia exclusiva confere: " + $referenceMatches)
    Write-Host ("Sem plano compartilhado: " + $noSharedPlan)
    Write-Host ("Sem card_id: " + $noCard)
    Write-Host ("Sem payment_method_id: " + $noPaymentMethod)
    Write-Host ("Campo payer_email presente na resposta: " + $payerEmailPresent)
    Write-Host "Valor de payer_email nao sera exibido nem comparado neste relatorio."
    Write-Host ("Recorrencia mensal: " + $frequencyMatches)
    Write-Host ("Valor R$ 37,00 BRL: " + $amountMatches)
    Write-Host ("Free trial de 183 dias: " + $trialMatches)
    Write-Host ("first_invoice_offset de 183 dias: " + $offsetMatches)
    Write-Host ("Criacao dentro da janela de reserva de 30 minutos: " + $dateCreatedValid)
    Write-Host ("Proxima cobranca nao antecipa seis meses de calendario: " + $nextPaymentValid)
    Write-Host ("Proxima cobranca confere com date_created + 183 dias: " + $offsetDateValid)
    Write-Host ("Live mode: " + $liveMode)
    Write-Host ("Data de criacao: " + [string]$subscription.date_created)
    Write-Host ("Proxima cobranca: " + [string]$subscription.next_payment_date)
    Write-Host ("Faturas encontradas: " + $invoices.Total + " | Consulta completa: " + $invoices.Complete)
    Write-Host ("Pagamentos com referencia CP045: " + $payments.Total + " | Consulta completa: " + $payments.Complete)
    Write-Host ""

    $coreOk = $idMatches -and $statusPending -and $payerIdMatches -and $sellerIdMatches -and
              $appIdMatches -and $referenceMatches -and $noSharedPlan -and $noCard -and
              $noPaymentMethod -and $frequencyMatches -and $amountMatches -and
              $trialMatches -and $offsetMatches -and $dateCreatedValid -and $nextPaymentValid -and
              $offsetDateValid -and $invoices.Complete -and
              $payments.Complete -and ($invoices.Total -eq 0) -and ($payments.Total -eq 0) -and
              ($liveMode -ne "True")

    if ($coreOk) {
        Write-Host "CP045_739C_GET_RECONCILIATION_CORE_OK" -ForegroundColor Green
        Write-Host "A identidade foi confirmada pelo payer_id; payer_email foi tratado como campo informativo fora do contrato GET documentado."
    } else {
        Write-Host "CP045_739C_GET_RECONCILIATION_REVIEW_REQUIRED" -ForegroundColor Yellow
        Write-Host "Nao altere nem repita a pre-aprovacao. Encaminhe este relatorio sem credenciais."
    }
    Write-Host "Nenhuma escrita foi executada."
}
catch {
    Write-Host ""
    Write-Host ("CONCILIACAO GET INTERROMPIDA: " + $_.Exception.Message) -ForegroundColor Yellow
    Write-Host "Nenhuma escrita foi executada."
}
finally {
    if ($script:Client) { $script:Client.Dispose() }
    if ($handler) { $handler.Dispose() }
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    if ($secureToken) { $secureToken.Dispose() }
    $token = $null
}
