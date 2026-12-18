# CP-MALHAS.06 — Homologação e plano de publicação controlada

## Escopo e evidências
A CP-MALHAS.02–05 foi integrada na branch feature/cp-malhas-02-catalogo.
O workflow cp-malhas06.yml usa Chromium real, Flask e PostgreSQL 18 descartável,
com empresas/teares fictícios e acesso externo bloqueado. O script valida
admin → cadastro/edição do tear → busca/CSV/JSON → desativação/reativação,
isolamento entre empresas, CSRF e preservação financeira. Mede o layout com
320×720, 390×844, 768×1024, 1024×768 e 1440×900. As capturas de teste são
artefatos temporários de dados fictícios; não há alteração no Render nesta etapa.

## Gate CP-MALHAS.07 (somente após aprovação)
1. Reconfirmar branch/commit homologado e main; se houver alterações concorrentes,
   comparar e reexecutar os gates necessários. Usar PR, verificar checks e
   congelar o commit exato a publicar. Identificar explicitamente workspace,
   serviço Render AcheTece de produção e banco PostgreSQL correspondente.
2. Confirmar implantação automática desativada antes do merge, implantação
   anteriormente estável e procedimento de retorno. Verificar acesso e backup/
   recuperação do banco (proteger a Qualitex e quaisquer novos registros reais).
   Registrar contagens e identificadores reais em modo somente leitura, sem
   expor dados pessoais. Não criar empresas/teares fictícios em produção.
3. Auditar a existência, proprietário e permissões das duas tabelas. Se ausentes,
   executar a migração `migrations/cp_malhas_001_catalogo.sql` como papel autorizado,
   em transação, com timeout previsto e verificação de integridade. Se estrutura
   incompatível ou permissões inadequadas, parar sem forçar DDL. Se já compatível,
   confirmar estado sem resetar catálogo/vínculos. Confirmar 24 nomes iniciais
   apenas quando for uma instalação nova, sem associar malhas a teares por inferência.
   A versão anterior da aplicação é compatível com as novas tabelas (migração aditiva).
4. Integrar a branch por PR e publicar manualmente no serviço correto o SHA
   aprovado; acompanhar build, logs, saúde e domínio oficial.
5. Validar HTTP, home, filtro, opções, combinação, CSV, perfil/menus, autenticação e
   regras de visibilidade. Conferir painel admin e formulários autorizados, sem
   efetuar mutações fictícias na base. Pedir à Qualitex que informe capacidades
   reais de seus teares; somente ela ou responsável autorizado deve fazê-lo.
   Sem cadastro real com vínculo, resultado vazio é esperado; não simular sucesso
   em produção com dados fictícios. Registrar o período efetivo de monitoramento.
6. Se falhar: suspender publicação e voltar ao commit/deploy anterior conhecido.
   Manter as tabelas aditivas e quaisquer vínculos reais; nunca derrubar tabelas
   ou restaurar snapshot indiscriminadamente. Restaurar banco só se necessário,
   com impacto auditado e autorização específica.
7. Documentar exatamente o commit, deploy, migração, checagens, preservação da
   Qualitex e eventuais limitações reais; finalizar CP-MALHAS.07 somente após
   evidência de publicação e estabilidade observada.
