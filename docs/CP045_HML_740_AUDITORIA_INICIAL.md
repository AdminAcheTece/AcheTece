# CP045-HML.7.40 — Homologação integrada do motor de gratuidade

## Estado inicial e limites

Branch isolada: `feature/cp045-hml-740-integracao-motor-gratuidade`.

Base: `feature/cp045-hml-739c-calendario-dinamico-externo`, após a conciliação GET externa da pré-aprovação de teste já existente.

Esta etapa não autoriza:
- POST/PUT/PATCH/DELETE ao Mercado Pago;
- criação, autorização, pausa ou cancelamento de assinaturas;
- checkout, cartão ou cobrança;
- acesso a bancos Render ou produção;
- migrações em bancos existentes;
- merge, publicação ou deploy.

O workflow 7.40 cria PostgreSQL efêmero no runner do GitHub Actions e instala as migrações 001–010 somente nesse banco descartável. As migrações 001–010 não são alteradas nesta etapa.

## Auditoria técnica inicial

### Componentes encontrados

- `cp045_trial_737a.py`: cálculo de prazo dinâmico e payload simulado.
- `cp045_calendar_739b.py`: regra civil de seis meses e validação simulada.
- `cp045_adapter_737b.py`: segregação de ambiente, termos, elegibilidade e validação simulada do provedor.
- `cp045_integration_737c.py`: leitura de fixtures PostgreSQL e GET simulado.
- `cp045_individual.py`: ensaio transacional local com rollback forçado.
- `cp045_individual_737e.py`: registro de termos e projeção teórica sob guarda de CI descartável.
- `cp045_finance.py`, `cp045_mp_hml.py`, `cp045_webhooks.py`: domínio financeiro, validação de respostas e processamento de eventos.
- Migrações experimentais 009 e 010: modalidade individual, termos imutáveis, elegibilidade e proteção de identidade/concorrência.

### Bloqueios de integração identificados

A auditoria do código não permite declarar o motor integrado ao fluxo real de contratação do AcheTece. Há bloqueios objetivos:

1. `cp043_campaign_repository.py` projeta `accepting=false`; o próprio comentário determina que novas adesões permaneçam bloqueadas até integração separadamente aprovada do provedor.
2. `cp045_admin.py` integra somente o painel administrativo. Seu contrato declara que não cria rotas públicas de inscrição, não chama provedores e não inicia tarefas financeiras.
3. `cp045_individual.py::ensaiar` é um ensaio transacional com `transaction(force_rollback=True)`, não uma rota de contratação ou integração de produção.
4. A função `cp045_webhooks._local` aceita somente o banco `achetece_cp045_ci`, enquanto as migrações 009/010 e os testes PostgreSQL atuais usam `achetece_cp045_737c`. O contrato de ambiente precisa ser unificado de forma estritamente descartável.
5. O ensaio individual chama `wh.preparar`, que encaminha a adesão para `aguardando_provedor`. A migração 009 bloqueia explicitamente essa transição para campanhas individuais. Portanto, o caminho integrado positivo não pode ser considerado homologado até existir uma transição individual de pré-autorização, segura e testada, sem liberar checkout/cobrança.

Esses pontos são bloqueios de implementação, não falhas da conciliação Mercado Pago 7.39C. Não devem ser contornados removendo os bloqueios ou ativando inscrições públicas.

## Testes adicionados nesta etapa

- `tests/test_cp045_740_integration_boundary.py`: contrato estático que verifica o bloqueio público, os limites do adaptador administrativo, o rollback do ensaio e a separação entre fixture 737E e orquestração 7.40.
- `.github/workflows/cp045-hml-740.yml`: workflow isolado para regressão Python, contrato de integração da aplicação, migrações 001–008, regressão PostgreSQL 737D, migração 009, testes individuais 737E, migração 010 e testes concorrentes 738.

O workflow não usa secrets, credenciais financeiras, Render, nem rede de pagamento. O PostgreSQL é serviço efêmero do runner.

## Critérios para aprovação integral da CP045-HML.7.40

1. Regressões Python e PostgreSQL 001–010 aprovadas no CI descartável.
2. Contrato explícito de ambiente descartável compatível entre os módulos de orquestração e webhook.
3. Fluxo individual transacional integrado que persiste reserva/aceite/termos e calcula o calendário sem iniciar chamada externa.
4. Caminho compartilhado preservado, sem alteração de comportamento.
5. Testes de concorrência por empresa, CNPJ, pagador e última vaga.
6. Testes provando ausência de checkout, POST externo, autorização, contrato financeiro e liberação de acesso.
7. Somente após aprovação técnica separada, desenhar um adaptador de provedor; nenhuma ativação pública nesta etapa.

## Estado atual

**Em andamento — auditoria identificou bloqueios de integração.**

A CP045-HML.7.39C permanece aprovada em seu escopo próprio: a pré-aprovação de teste existente foi conciliada por GET, com trial de 183 dias, Application ID correspondente e zero faturas/pagamentos no relatório fornecido pelo operador.

A CP045-HML.7.40 não será declarada aprovada apenas porque os testes de regressão existentes passam. A integração individual ponta a ponta permanece bloqueada pelos itens 4 e 5 da auditoria acima. O workflow 7.40 fornece evidência de regressão e proteção, não substitui essa integração ausente.
