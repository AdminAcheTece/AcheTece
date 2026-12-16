# CP-GRAT.03 — notificações de vencimento da gratuidade

## Objetivo
Notificar cada malharia sobre o vencimento próximo de sua gratuidade, com registro no Portal da Malharia e envio de e-mail conforme preferências.

## Gatilhos
- 7 dias antes do vencimento.
- 1 dia antes do vencimento.
- Datas avaliadas pelo calendário de America/Sao_Paulo.
- A rotina é executada diariamente pelo comando Flask `flask enviar-lembretes-gratuidade`.

## Canais e preferências
- Aviso no Portal da Malharia, na seção Configurações > Notificações.
- E-mail para o endereço cadastrado da própria malharia.
- Preferências separadas para receber avisos no portal e por e-mail.
- As preferências existentes são preservadas; para contas sem configuração anterior, os dois canais começam habilitados.
- Membros da equipe não recebem e-mails administrativos nem têm acesso às preferências do administrador.

## Idempotência e rastreabilidade
- Tabela `portal_lembrete_gratuidade`.
- Chave única por empresa, instante final de vigência e marco de aviso (7d/1d).
- Execuções repetidas não criam notificações duplicadas.
- Situação do e-mail registrada como enviado, falhou, pendente ou desativado.
- Falha de e-mail não apaga o aviso no portal.

## Agendamento
A rotina não é iniciada automaticamente pelo processo web. Para ativá-la após homologação, configurar um Render Cron Job independente do serviço web:
- Comando: `flask --app main enviar-lembretes-gratuidade`
- Frequência sugerida: diariamente às 15:00 UTC (12:00 em Brasília).
- O job deve usar somente as variáveis de ambiente próprias do AcheTece necessárias ao serviço web.
- A configuração do Cron Job em Render fica para etapa posterior, após autorização específica de publicação.

## Segurança e limites
- Não altera pagamentos, assinaturas, datas de vigência ou contratos.
- Não cria cobrança nem checkout automático.
- Não usa credenciais, dados, serviços ou infraestrutura da GL Têxtil.
- Nenhum e-mail é enviado durante a homologação automatizada: os testes ativam MAIL_SUPPRESS_SEND.
- Nenhuma alteração de produção ou agendamento real nesta etapa.
