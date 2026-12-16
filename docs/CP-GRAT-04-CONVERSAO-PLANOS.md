# CP-GRAT.04 — conversão para os planos mensal e anual

## Objetivo
Permitir que a malharia contrate um plano durante ou depois dos 90 dias gratuitos sem perder o benefício e sem sobrepor períodos pagos.

## Regras de vigência
- A data real da aprovação continua em `empresa.data_pagamento`.
- O início de cobertura paga fica em `empresa.assinatura_inicio_em`.
- A intenção de checkout registra `billing_intent.scheduled_start_at`.
- Durante a gratuidade, a cobertura paga começa no dia seguinte ao fim dos 90 dias, respeitando a data/hora exata gravada no cadastro.
- Depois do vencimento, a cobertura paga começa na aprovação ou no início do ciclo mensal confirmado pelo provedor.
- Se já existir vigência paga, a nova vigência começa após o fim do período já contratado.
- A publicação pública considera a gratuidade ativa ou a assinatura paga dentro de sua janela de cobertura.

## Mercado Pago
- O plano mensal usa a API de pré-aprovação em estado `pending`, enviando `auto_recurring.start_date` ISO 8601 quando a contratação for antecipada.
- O plano anual usa Checkout Pro; a cobrança pode ser aprovada agora, mas o período de cobertura é registrado para iniciar após a gratuidade.
- O início futuro mensal é validado novamente contra a data do ciclo da fatura autenticada.
- A idempotência e as validações existentes de referência, recebedor, moeda, valor, ambiente e comprador permanecem obrigatórias.

## Compatibilidade e segurança
- `assinatura_ativa` continua representando somente cobertura paga.
- Os novos campos ORM são carregados sob demanda; sem a feature flag e a migração confirmada, o fluxo financeiro anterior permanece inalterado.
- Sem alterar planos, preços ou credenciais existentes.
- Nenhuma chamada ao provedor é feita pelos testes locais.

## Banco
Migração aditiva `sql730/011_cp_gratuidade_inicio_pago.sql`. Não é executada automaticamente no boot.
