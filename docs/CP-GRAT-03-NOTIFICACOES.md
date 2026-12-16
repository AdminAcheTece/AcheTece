# CP-GRAT.03 — notificações da gratuidade

## Objetivo
Notificar a malharia no portal e por e-mail antes e depois do encerramento do período gratuito.

## Eventos
- 7 dias restantes: aviso de proximidade do vencimento.
- 1 dia restante: aviso de encerramento no dia seguinte.
- Período encerrado: aviso de suspensão da publicação até a contratação de um plano.

## Idempotência e reenvio
- Uma linha por empresa e evento, protegida por unicidade em `(empresa_id, chave)`.
- A notificação do portal é persistida antes da tentativa de e-mail.
- E-mails pendentes são reprocessados em execuções seguintes.
- Estados de e-mail: `pendente`, `enviado` e `suprimido` quando o ambiente de teste está configurado para não enviar mensagens reais.
- O painel de notificações existente passa a ler os avisos persistidos.

## Agendamento
Comando diário:
```bash
flask --app main enviar-lembretes-gratuidade
```
Agendar às 12h (America/Sao_Paulo) por Cron Job no Render após a homologação do comando.

## Banco
Migração aditiva `sql730/010_cp_gratuidade_notificacoes.sql`. A aplicação não cria nem altera a tabela automaticamente no boot.

## Segurança
O comando exige a feature flag CP-GRAT ativa e a confirmação da migração no banco. Nenhum pagamento, assinatura ou status financeiro é alterado.
