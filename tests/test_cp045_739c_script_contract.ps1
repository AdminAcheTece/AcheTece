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
if ($content -notmatch 'v1/payments/') { throw "Falta GET individual do pagamento de origem." }
if ($content -notmatch 'ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID') { throw "Falta referencia a fonte de pagamento configurada no Render HML." }
if ($content -notmatch 'ACHETECE_HML_MP_TEST_PAYER_EMAIL') { throw "Falta comparacao com o e-mail configurado no Render HML." }
if ($content -notmatch 'payer\.id') { throw "Falta validacao do ID do comprador." }
if ($content -notmatch 'collector_id') { throw "Falta validacao do ID do vendedor." }
if ($content -notmatch 'first_invoice_offset') { throw "Falta validacao do first_invoice_offset." }
if ($content -notmatch 'next_payment_date') { throw "Falta validacao do next_payment_date." }
if ($content -notmatch '\$ExpectedApplicationId\s*=\s*"4186189273589231"') { throw "Application ID nao corresponde a AcheTece Staging confirmada no painel." }
if ($content -match '188079970805|achetece-v1-fd0f21b7bf304a7c9e17800886b3ca91') { throw "Pagamento de origem divergente hardcoded voltou ao script." }
if ($content -match '\$_\.live_mode\s*-eq\s*\$false') { throw "O script nao pode rejeitar pagamento legado apenas por live_mode=true." }
$sourceStart = $content.IndexOf('function Test-SourceTestPayment {')
$sourceEnd = $content.IndexOf('function Test-CreatedPreapproval {', $sourceStart)
if ($sourceStart -lt 0 -or $sourceEnd -lt 0) { throw "Funcao de validacao da fonte nao localizada." }
$sourceFunction = $content.Substring($sourceStart, $sourceEnd - $sourceStart)
if ($sourceFunction -match 'v1/payments/search') { throw "A fonte de identidade deve usar GET por ID, nao busca ampla." }

$paymentGetIndex = $sourceFunction.IndexOf('$payment = Invoke-MP -Method GET')
$emailPromptIndex = $sourceFunction.IndexOf('$configuredEmailSecure = Read-Host')
$paymentEmailCheckIndex = $sourceFunction.IndexOf('$email -match $TestPayerPattern')
$emailMatchIndex = $sourceFunction.IndexOf('$email -ceq $configuredEmail')
if ($paymentGetIndex -lt 0 -or $emailPromptIndex -lt 0 -or $paymentEmailCheckIndex -lt 0 -or $emailMatchIndex -lt 0) { throw "Validacao sequencial do pagamento e email incompleta." }
if ($paymentGetIndex -gt $emailPromptIndex -or $paymentEmailCheckIndex -gt $emailPromptIndex -or $emailMatchIndex -lt $emailPromptIndex) { throw "O GET e a validacao do email real devem ocorrer antes da comparacao com o email configurado." }

if ($sourceFunction -notmatch 'User ID do comprador retornado:') { throw "Falta diagnostico local do payer_id retornado." }
if ($sourceFunction -notmatch 'Comprador esperado confere:') { throw "Falta comparacao explicita do comprador." }
if ($sourceFunction -match 'Write-Host.*payer\.email|Write-Host.*configuredEmail') { throw "O diagnostico nao pode imprimir email do pagador." }

Write-Host "CP045_739C_SCRIPT_CONTRACT_OK one_post_pending_no_card_no_checkout_no_db_no_render_exact_source_payment_get" -ForegroundColor Green
