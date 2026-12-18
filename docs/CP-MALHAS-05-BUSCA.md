# CP-MALHAS.05 — Filtro público por tipo de malha

- Campo prioritário **Tipo de malha** na home, seleção única por vez, opção "Todas as malhas", antes dos filtros técnicos existentes.
- Catálogo ativo é carregado diretamente em ordem alfabética; valores são IDs estáveis, nomes vêm do cadastro admin.
- GET `tipo_malha=<id>` aplicado em conjunto (AND, no mesmo tear) com os filtros técnicos, localização e códigos.
- Consulta correlacionada EXISTS em teares_tipos_malhas e tipos_malhas (somente ativos); reutiliza integralmente a base de elegibilidade empresa_publicavel() e tear ativo. Não duplica linhas.
- O parâmetro acompanha chips, paginação, link de perfil/identificação, volta à busca, /busca e /exportar. CSV conserva o formato original.
- /utils/empresas_json recebe o filtro opcional; com escopo pagantes, retorna apenas empresas elegíveis com teares ativos compatíveis, contando os correspondentes. Sem parâmetro, mantém contrato anterior. Outros escopos continuam bloqueados.
- IDs inválidos, repetidos, inexistentes ou inativos retornam zero resultados; sem migração, a busca antiga é mantida, mas uma seleção explícita não retorna resultados.
- Tipos ativos sem vínculo são listados para permitir pesquisa do catálogo, e retornam zero resultados até que uma empresa selecione o tipo.
- Sem alterações em assinaturas, gratuidade, pagamentos, cadastro das empresas, contato ou dados reais.
- Migração CP-MALHAS.02 é pré-requisito para que a nova opção apareça. Teste isolado:
  `ACHETECE_CP_MALHAS_BUSCA_TEST_DSN` (exclusivamente loopback; banco `achetece_cp_malhas_busca_test`),
  `python -m unittest discover -s tests -p 'test_cp_malhas_busca.py' -v`.
- Homologação real em navegador e publicação ficam para os checkpoints posteriores.
