# CP-MALHAS.04 — Tipos de malhas por tear

- Formulários existentes: /teares/cadastrar, /painel/teares (alias) e /editar_tear/<id>.
- Campo opcional, com checkboxes acessíveis, lista alfabética e seleção múltipla sem limite funcional.
- Carregamento direto de public.tipos_malhas: apenas ativos, mais os inativos já vinculados ao tear editado (somente leitura).
- Cadastro/edição de características e vínculos na mesma transação; sem commit próprio e sem DDL.
- Identificadores positivos, existentes e ativos, sem duplicação; proprietário e CSRF existentes preservados.
- Edição de capacidades serializada por lock do tear; lock compartilhado dos tipos selecionados até o commit.
- Marcador de formulário diferencia a seleção vazia (remove apenas vínculos ativos) de POST legado sem campo (preserva vínculos).
- Sem migração, o formulário legado permanece utilizável; POST com seleção explícita retorna 503 e não grava o tear.
- Excluir tear utiliza a FK ON DELETE CASCADE da CP-MALHAS.02; não exclui o catálogo.
- Sem alterações na busca pública, perfil comercial, cadastro de empresa, assinatura ou pagamento.
- Aplicar a migração CP-MALHAS.02 antes da homologação/publicação. Testes HTTP em PostgreSQL descartável:
  `ACHETECE_CP_MALHAS_TEARES_TEST_DSN` (exclusivamente loopback; banco `achetece_cp_malhas_teares_test`);
  `python -m unittest discover -s tests -p 'test_cp_malhas_teares.py' -v`.
- Homologação visual real e integração com a pesquisa pública são etapas posteriores.
