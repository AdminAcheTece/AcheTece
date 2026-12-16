# CP045-HML.7.41 — Engenharia do fluxo de pré-aprovação individual

## Estado e fronteiras

Branch: \`feature/cp045-hml-741-preapproval-individual\`, criada a partir da cabeça homologada 7.40.

Esta entrega implementa somente o contrato puro de payload e validação, com testes simulados. Não há cliente HTTP, credenciais, POST/GET remoto, criação de pré-aprovação, abertura de checkout, alteração de banco Render, migração aplicada, ativação pública, merge ou deploy.

## Descoberta técnica na documentação oficial

A API de Assinaturas permite criar uma assinatura sem plano em \`POST /preapproval\`. Para o fluxo pendente, o contrato usa \`status=pending\`, \`payer_email\`, \`back_url\`, \`external_reference\` e \`auto_recurring\`. O teste grátis é definido em \`auto_recurring.free_trial.frequency\` com unidade \`days\` ou \`months\`. O retorno pendente fornece \`init_point\` para o comprador configurar o meio de pagamento. A assinatura com plano não é adequada ao desenho individual: com plano, a API ignora o status enviado e cria a assinatura autorizada, exigindo o meio de pagamento conforme as regras do endpoint.

Documentação consultada:
- Criar assinatura: https://www.mercadopago.com.br/developers/pt/reference/online-payments/subscriptions/create-preapproval/post
- Testar assinatura: https://www.mercadopago.com.br/developers/pt/docs/subscriptions/integration-test/payment-approval
- Gerenciamento e teste grátis: https://www.mercadopago.com.br/developers/pt/docs/subscriptions/subscription-management

## Contrato implementado (offline)

Novo módulo \`cp045_mp_individual_741.py\`:
- constrói o payload de pré-aprovação pendente, sem plano, cartão ou saldo em conta;
- exige e-mail de comprador TESTUSER no escopo de homologação;
- restringe \`back_url\` ao domínio AcheTece HTTPS;
- valida retorno pendente, identidade vendedor/aplicação, referência, modo de teste, recorrência, trial e URL de checkout;
- valida o snapshot autorizado pós-checkout, incluindo payer ID, calendário mínimo da primeira cobrança, resumo zerado e busca completa de faturas sem registros;
- retorna flags que mantêm o acesso bloqueado. Não grava contrato nem libera acesso.

O workflow 7.41 executa o novo contrato offline em conjunto com toda a regressão PostgreSQL 7.40.

## Decisões de segurança

1. A criação pendente não é autorização nem confirmação de benefício.
2. Não repetir POST em caso de timeout ou resposta ambígua. O resultado deve entrar em reconciliação por referência externa antes de qualquer tentativa adicional.
3. Não aceitar plano compartilhado na modalidade individual.
4. Não enviar \`card_token_id\` nem \`account_money\` na criação pendente.
5. Não confiar em retorno do navegador para status, payer ID, valor ou calendário.
6. Não liberar acesso com base apenas no webhook: o servidor deve consultar a API e validar o objeto completo.
7. O teste de assinatura do Mercado Pago exige vendedor e comprador TESTUSER do mesmo país. A documentação informa que Assinaturas usa as credenciais de produção da conta vendedora de teste; isso não significa credencial de produção da conta real.
8. O checkout com cartão de teste pode produzir uma cobrança de validação mínima, automaticamente estornada. Por isso nenhum checkout com cartão será executado sem aprovação operacional específica.

## Bloqueio de arquitetura identificado antes do POST real

O esquema experimental 009/010 ainda não oferece persistência adequada para a fase externa individual:
- \`individual_termos.pagador\` e \`pagador_guard.pagador\` são NOT NULL e UNIQUE, mas o payer ID real só fica disponível depois de o comprador concluir o checkout;
- a trigger 009 bloqueia a transição individual de \`reservada\` para \`aguardando_provedor\` e bloqueia a gravação do \`mp_assinatura_id\`;
- não há registro durável de tentativa externa, hash do payload, estado de envio, resposta ambígua e reconciliação por \`external_reference\`.

Não contornar essas restrições. A próxima subetapa deverá propor migração experimental 011 em banco efêmero, com uma tabela de operação externa/idempotência e separação entre identidade interna da adesão e payer ID confirmado pelo Mercado Pago. A liberação de vaga em caso de timeout só poderá ocorrer após prova GET de que a pré-aprovação não existe ou foi encerrada.

## Próximos critérios de homologação

- revisão da migração 011 e dos estados permitidos;
- testes de concorrência e replay;
- transporte HTTP isolado e com allowlist de host;
- primeiro GET de identidade do vendedor TESTUSER;
- POST de pré-aprovação pendente apenas com credencial da conta vendedora TESTUSER;
- conciliação GET da pré-aprovação criada;
- checkout pelo comprador TESTUSER, somente após confirmação operacional;
- GET de autorização e busca paginada de faturas;
- nenhuma integração com produção até aprovação de todos os gates.

**Estado desta entrega: contrato offline implementado; integração remota e migração 011 ainda bloqueadas.**
