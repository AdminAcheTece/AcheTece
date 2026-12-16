$ErrorActionPreference = "Stop"
$path = Join-Path $PSScriptRoot "..\scripts\CP045_HML_739C_reconciliar_preapproval_somente_GET.ps1"
$content = Get-Content -LiteralPath $path -Raw
$tokens = $null
$parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path $path).Path, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) { throw ("Erro de sintaxe no reconciliador GET: " + ($parseErrors[0].Message)) }

if ($content -notmatch '\[System\.Net\.Http\.HttpMethod\]::Get') { throw "A rotina deve usar HttpMethod GET." }
if ($content -match '\[System\.Net\.Http\.HttpMethod\]::(Post|Put|Delete|Patch)') { throw "Metodo de escrita encontrado." }
if ($content -match 'Invoke-RestMethod\s+-Method\s+(Post|Put|Delete|Patch)|Invoke-WebRequest\s+-Method\s+(Post|Put|Delete|Patch)') { throw "Cmdlet de escrita encontrado." }
if ($content -match 'card_token_id|init_point\s*=|preapproval_plan_id\s*=') { throw "Campo ou fluxo de checkout/cartao/plano nao permitido." }
if ($content -notmatch 'preapproval/".*\$PreapprovalId') { throw "Falta GET da pre-aprovacao especifica." }
if ($content -notmatch 'authorized_payments/search') { throw "Falta GET das faturas da assinatura." }
if ($content -notmatch 'v1/payments/search') { throw "Falta GET dos pagamentos da referencia." }
if ($content -notmatch '\$ExpectedBuyerId\s*=\s*"3938808800"') { throw "Buyer ID CP045 divergente." }
if ($content -notmatch '\$ExpectedSellerId\s*=\s*"2569815840"') { throw "Seller ID de teste divergente." }
if ($content -notmatch '\$ExpectedApplicationId\s*=\s*"3925551359470237"') { throw "Application ID das credenciais de teste divergente." }
if ($content -notmatch '\$PreapprovalId\s*=\s*"87b7b780687047b0b4c38fcd6f62b351"') { throw "ID da pre-aprovacao alvo divergente." }
if ($content -notmatch 'payer_id') { throw "Falta validacao do payer_id." }
if ($content -notmatch 'payer_emailPresent|payerEmailPresent') { throw "Falta apenas identificar a presenca do campo payer_email sem expor o valor." }
if ($content -notmatch 'Application ID retornado pelo Mercado Pago') { throw "Falta exibir o application_id retornado para diagnostico." }
if ($content -notmatch 'Application ID esperado no script') { throw "Falta exibir o application_id esperado para comparacao." }
if ($content -match 'Write-Host.*\$subscription\.payer_email|Write-Host.*\$token|Write-Host.*\$init_point') { throw "Dado sensivel ou link nao pode ser impresso." }
if ($content -notmatch '2027-06-16T11:43:40') { throw "Data minima de seis meses nao foi fixada para conciliacao." }
if ($content -notmatch '2026-12-16T11:13:40' -or $content -notmatch '2026-12-16T11:43:40') { throw "Janela original de reserva nao foi fixada para conciliacao." }
if ($content -match 'Set-Content|Out-File|Export-Csv|Add-Content|Remove-Item|Set-Item') { throw "A rotina nao deve gravar arquivos nem alterar configuracoes locais." }

Write-Host "CP045_739C_GET_RECONCILIATION_CONTRACT_OK only_get_preapproval_invoices_payments_no_write_no_email_disclosure" -ForegroundColor Green
