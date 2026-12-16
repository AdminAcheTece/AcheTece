$ErrorActionPreference = "Stop"
$path = Join-Path $PSScriptRoot "..\scripts\CP045_HML_739C_homologar_calendario_dinamico.ps1"
$content = Get-Content -LiteralPath $path -Raw

$posts = [regex]::Matches($content, 'Invoke-MP\s+-Method\s+POST\s+-Path\s+"preapproval"')
if ($posts.Count -ne 1) { throw "Esperado exatamente um ponto de POST /preapproval; encontrados: $($posts.Count)" }

$payloadStart = $content.IndexOf('$payload = @{')
$payloadEnd = $content.IndexOf('$postAttempted = $true', $payloadStart)
if ($payloadStart -lt 0 -or $payloadEnd -lt 0) { throw "Bloco de payload nao localizado." }
$payload = $content.Substring($payloadStart, $payloadEnd - $payloadStart)

foreach ($forbidden in @('card_token_id\s*=','account_money\s*=','preapproval_plan_id\s*=','start_date\s*=')) {
    if ([regex]::IsMatch($payload, $forbidden)) { throw "Campo proibido encontrado no payload: $forbidden" }
}

if ($content -match 'Start-Process|Invoke-Item|\.init_point') { throw "O script nao pode abrir ou acessar init_point." }
if ($content -match 'cancel_subscription|/preapproval/.+PUT|Method\s+PUT') { throw "O script nao pode cancelar ou alterar assinaturas." }
if ($content -match 'INTERNAL_DATABASE_URL|DATABASE_URL|Render\.com/api|trigger_deploy') { throw "O script nao pode acessar banco ou Render." }
if ($content -notmatch 'authorized_payments/search') { throw "Falta verificacao GET de faturas." }
if ($content -notmatch 'v1/payments/search') { throw "Falta verificacao GET de pagamentos." }
if ($content -notmatch '"collector\.id"\s*=\s*\$ExpectedSellerId') { throw "A busca nao filtra o vendedor comprovado." }
if ($content -notmatch '"payer\.id"\s*=\s*\$ExpectedBuyerId') { throw "A busca nao filtra o comprador comprovado." }
if ($content -notmatch '\$_.live_mode\s*-eq\s*\$false') { throw "A busca nao exige pagamento de teste." }
if ($content -match '188079970805|achetece-v1-fd0f21b7bf304a7c9e17800886b3ca91|\$SourcePaymentId') { throw "O script nao pode depender do pagamento de origem divergente." }
if ($content -notmatch 'first_invoice_offset') { throw "Falta validacao do first_invoice_offset." }
if ($content -notmatch 'next_payment_date') { throw "Falta validacao do next_payment_date." }

Write-Host "CP045_739C_SCRIPT_CONTRACT_OK one_post_pending_no_card_no_checkout_no_db_no_render" -ForegroundColor Green
