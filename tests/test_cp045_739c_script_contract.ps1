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
if ($content -notmatch 'v1/payments/search') { throw "Falta verificacao GET de ausencia de pagamentos." }
if ($content -match 'ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID|ACHETECE_HML_MP_TEST_PAYER_EMAIL') { throw "A identidade CP045 nao pode depender das variaveis compartilhadas do comprador HML anterior." }
if ($content -match 'Test-SourceTestPayment|v1/payments/\$sourcePaymentId') { throw "A identidade nao pode depender do pagamento de origem da outra conta compradora." }
if ($content -notmatch 'payer_id') { throw "Falta validacao do ID do comprador retornado pela pre-aprovacao." }
if ($content -notmatch 'collector_id') { throw "Falta validacao do ID do vendedor." }
if ($content -notmatch 'first_invoice_offset') { throw "Falta validacao do first_invoice_offset." }
if ($content -notmatch 'next_payment_date') { throw "Falta validacao do next_payment_date." }
if ($content -notmatch '\$ExpectedBuyerId\s*=\s*"3938808800"') { throw "Buyer ID nao corresponde a conta AcheTece CP045 Comprador." }
if ($content -notmatch '\$ExpectedApplicationId\s*=\s*"4186189273589231"') { throw "Application ID nao corresponde a AcheTece Staging confirmada no painel." }

$buyerStart = $content.IndexOf('function Get-ConfirmedBuyerEmail {')
$buyerEnd = $content.IndexOf('function Test-CreatedPreapproval {', $buyerStart)
if ($buyerStart -lt 0 -or $buyerEnd -lt 0) { throw "Funcao de identidade do comprador CP045 nao localizada." }
$buyerFunction = $content.Substring($buyerStart, $buyerEnd - $buyerStart)

if ($buyerFunction -notmatch 'Read-Host.*User ID') { throw "Falta confirmacao do User ID no painel Mercado Pago." }
if ($buyerFunction -notmatch 'ExpectedBuyerId') { throw "Falta comparacao do User ID CP045 esperado." }
if ($buyerFunction -notmatch 'Read-CP045HiddenValue') { throw "O e-mail do comprador deve ser solicitado em entrada oculta." }
if ([regex]::Matches($buyerFunction, 'Read-CP045HiddenValue').Count -lt 2) { throw "O e-mail deve ser digitado duas vezes em entrada oculta." }
if ($buyerFunction -notmatch 'TestPayerPattern') { throw "Falta validacao do formato de e-mail TESTUSER." }
if ($buyerFunction -notmatch 'emailConfirmation') { throw "Falta comparacao das duas entradas de e-mail." }
if ($buyerFunction -match 'Write-Host.*email') { throw "O script nao pode imprimir o e-mail do comprador." }

if ($content -match 'Write-Host.*payerEmail|Write-Host.*PayerEmail|Write-Host.*payer_email') { throw "O script nao pode imprimir o e-mail do comprador." }
if ($content -match '188079970805|187868512909|achetece-v1-fd0f21b7bf304a7c9e17800886b3ca91') { throw "Pagamento antigo de outra conta nao pode ser hardcoded." }

Write-Host "CP045_739C_SCRIPT_CONTRACT_OK one_post_pending_cp045_buyer_email_hidden_no_card_no_checkout_no_db_no_render_post_get_identity" -ForegroundColor Green
