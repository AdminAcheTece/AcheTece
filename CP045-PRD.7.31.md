# Ensaio integrado em homologação

**Ensaio suspenso em 15/12/2026.** A segunda adesão do comprador ao plano resultou em pagamento aprovado de R$ 37 com live_mode verdadeiro, sem gratuidade. A próxima data indicada foi 15/01/2027. Conferir a fatura externa antes de concluir se houve débito real. A recorrência foi cancelada em operação separada às 16h29 de Brasília, com HTTP 200 e confirmação por nova consulta. Nenhum estorno foi solicitado. O roteiro abaixo descreve o fluxo anterior e não deve ser executado enquanto o incidente estiver aberto.

O serviço achetece-assinaturas-hml usa uma vaga fictícia, sem vínculo com um cadastro comercial. Acesse /hml/cp045/adesao com CP045_HML_CONVITE obtido no painel privado do Render. Alterar o convite invalida as sessões do ensaio. O convite não concede privilégios administrativos. Nunca copie credenciais do Mercado Pago para o formulário.

Aceitar o teste abre o checkout em outra aba. A reserva dura 30 minutos. Usar comprador e cartão de teste. Verificar 180 dias e R$ 37 mensais. O aceite se limita ao ensaio, sem alterar as condições da produção. Voltar à primeira aba e atualizar a situação. O retorno do navegador não confirma o benefício.

O Gunicorn inicia um consumidor por processo. Um bloqueio de sessão no PostgreSQL serializa os ciclos. O intervalo é de 45 segundos mais o processamento enquanto o serviço estiver acordado. Após a confirmação, a busca de faturas ocorre em intervalos de pelo menos dez minutos. Manter /webhook no painel atual. A descoberta usa GET autenticado e a fila CP045. A rota financeira separada continua disponível para testes assinados. O serviço gratuito pode dormir.

Um plano compartilhado pode não devolver referência externa. A única reserva do ensaio permite correlacionar uma assinatura nova por janela, vendedor de teste, aplicação, pagador, valor e plano. Uma referência divergente, dados ausentes de cobrança, ambiguidade ou prazo expirado impedem a liberação. Conferir cp045_hml.ensaio, cp045_fin.caixa e cp045_fin.processamento antes de investigar um bloqueio. Não abrir outra assinatura. O benefício aparece somente na tela de homologação. A rotina não inicia cobrança nem cancela a assinatura remota.

O teste de PostgreSQL tests/ciclo731.py usa banco descartável local com migrações, sem acesso ao Mercado Pago. O teste de interface valida convite, CSRF e aceite. A autorização do comprador e a confirmação da API ainda precisam ser verificadas no ensaio hospedado.
