# CP045-PRD.7.30 — Estrutura de homologação

O serviço achetece-assinaturas-hml usa achetece_release_v1_test. O pacote sql730 corresponde à revisão e4b7172 do PR 23. A instalação de 001 a 008 ocorreu em uma transação no deploy 5ac5f7a. A 004 valida privilégios das colunas de empresa e não grava versão própria. Verificar as sete versões e as permissões. O operador não tem acesso ao esquema financeiro.

O deploy 3d25f91 executou ensaio730 em transações revertidas com API simulada. Os seis casos verificaram assinatura, reentrega, cancelamento, tolerância de cinco dias e estado de cancelamento aos 30 dias, regularização, e o calendário de 180 dias. Os testes podem consumir números de sequências. A versão final não executa o instalador nem o ensaio no início.

## Operação

- Manter /webhook para a integração existente. A amostra 123456 permanece isolada em cp045_hml.recibos.
- /hml/cp045/financeiro exige HMAC, live_mode falso, identificador diferente da amostra e tópicos coerentes. HTTP 202 indica gravação na caixa. Nenhum benefício é concedido pelo recebimento.
- O comando flask --app main cp045-conciliar processa uma pendência com GET e CP045_HML_ACCESS_TOKEN dedicado de teste com prefixo TEST-. Não usar token de produção. Uma execução sem pendências não altera contratos. Após cinco falhas a entrega exige revisão. Ainda não há agendamento automático.
- Antes de direcionar eventos do vendedor à rota financeira, confirmar credencial e vínculo entre reserva, referência, aceite, plano, vendedor, aplicação e pagador. A resposta da API precisa comprovar o calendário e a cobrança. Não assumir zero em resumos ausentes. A assinatura antiga feita pelo link direto não contém reserva CP045.
- Para suspender o processamento, manter a URL anterior e interromper o consumidor. Preservar filas e histórico. Não reimplantar as revisões temporárias de instalação ou ensaio.

A ativação de acesso no portal, o cancelamento remoto e a cobrança real continuam fora desta implantação.
