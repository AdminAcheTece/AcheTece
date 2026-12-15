# CP045-PRD.7.25 — Estrutura financeira isolada

Base 248192d. A migração 006 é candidata para homologação após 005.
O painel, o login, o checkout avulso e as variáveis de produção continuam independentes.
Não habilitar o provedor nem as adesões públicas nesta versão.

## Fronteira de confiança

O módulo usa psycopg com transações e linhas em tupla por padrão. O chamador
deve confirmar a transação externa antes de reconhecer a entrega. Não expor estas
funções como rotas. Apenas o migrador de testes opera a estrutura neste estágio.
A integração precisa de um papel financeiro dedicado com permissões mínimas.

Antes de reservar, uma fonte confiável deve validar o CNPJ normalizado da empresa
e consolidar todo o histórico pago e promocional, inclusive fora da CP045.
Registrar o resultado em cp045_fin.elegibilidade e invalidá-lo quando esse
histórico mudar. Sem evidência vigente, a adesão fica bloqueada. A importação
do legado e sua atualização transacional ainda dependem de uma fonte de CNPJ
confirmada. O índice global inclui reservas e adesões confirmadas mesmo canceladas.

## Operações

1. reservar devolve o identificador e o prazo de 30 minutos para a interface.
   encaminhar marca o contato antes da chamada externa. Usar a referência estável
   para conciliar respostas incertas. A rotina cp043_expire_reservations trata
   reservas intactas. conciliar_expiradas encaminha os casos com contato externo
   para revisão sem devolver prematuramente a vaga.
2. confirmar exige autorização verificada, identidade da assinatura, referência
   à prova do aceite e data com fuso. O adaptador deve conferir ambiente, conta
   recebedora, plano, referência externa, calendário e ausência de cobrança inicial.
3. registrar recebe fatos validados no provedor. Usar chaves estáveis por evento,
   IDs de pagamento, competência sequencial a partir de 1 e centavos BRL.
   False significa repetição sem efeito financeiro. Divergências, falhas de
   integridade e eventos fora de ordem exigem reconciliação. A futura caixa
   de entrada deve guardar essas entregas separadamente, sem dados de cartão.
4. situacao calcula o estado atual, sem alterar Empresa.data_pagamento. Os meses
   usam a data de adesão em São Paulo e o último dia válido do mês. A tolerância
   começa na primeira recusa e termina ao completar cinco dias. Uma aprovação
   liquida a competência original. A chegada tardia de pagamento após o prazo
   de cancelamento exige conciliação. Estorno ou contestação sinaliza revisão.
   O login atual não consome essa projeção.
5. A view cp045_fin.cancelamentos indica quando solicitar o cancelamento.
   O futuro executor deve selecionar prazos vencidos, revalidar a situação sob
   bloqueio e consultar o provedor antes de repetir. Somente a confirmação
   externa gera o evento cancelada. O acesso permanece até o fim gratuito
   ou pago. Não há reembolso automático.
6. cp045_fin.aviso registra os 11 tipos de comunicação por adesão e competência.
   O futuro remetente deve validar o estado antes do envio, descartar avisos
   ultrapassados e usar uma chave estável no serviço de e-mail. A unicidade
   local não garante entrega única por um serviço externo.

## Verificação

Executar tests/cp045_ci.sh somente em PostgreSQL 18 descartável conforme o
fluxo de CI existente. Os perfis super, managed e recovery utilizam bancos
separados. O último teste confirma dados fictícios em duas conexões concorrentes.
A migração rejeita instalações com adesões confirmadas ou reservas em andamento
até revisão e reconciliação. Não há rotina automática de exclusão do histórico.

## Revisão 7.25A

A confirmação consulta o relógio depois de obter os bloqueios da adesão e da
elegibilidade. O instante de expiração já está fora do prazo. Cada identificador
de entrega aceito fica associado a um único evento em cp045_fin.entrega,
inclusive nas reentregas. Colisões revertem a transação. Essa tabela não
substitui o registro futuro de mensagens ainda não verificadas ou rejeitadas.

A migração interrompe a instalação se o operador herdar privilégios financeiros.
Gatilhos barram UPDATE, DELETE e TRUNCATE do histórico. Proprietários e
superusuários ainda podem alterar o esquema. Não usar essas identidades
na integração. O teste concorrente usa uma base descartável e dados fictícios.
