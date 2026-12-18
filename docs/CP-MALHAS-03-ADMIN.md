# CP-MALHAS.03 — Catálogo administrativo de tipos de malhas

## Escopo
Novo menu **Tipos de Malhas** no painel administrativo existente. O catálogo
centralizado permite listar, pesquisar, filtrar, cadastrar, editar e ativar
ou desativar tipos de malhas. A quantidade de teares vinculados é exibida.
A pesquisa ignora acentos e maiúsculas/minúsculas; a ordenação é alfabética.
Não existe exclusão física pela interface.

## Proteções
- Autenticação administrativa e proteção CSRF existentes.
- Dados PostgreSQL, consultas parametrizadas e validação de nomes.
- Unicidade normalizada pelo índice da migração CP-MALHAS.02.
- Alteração de status explícita e idempotente; edição preserva os vínculos.
- Sem criação automática de tabelas: a migração CP-MALHAS.02 é pré-requisito.
- Sem alterações em pagamentos, planos, gratuidade, cadastro de empresas,
  visibilidade pública ou cadastro de teares nesta etapa.

## Testes
`ACHETECE_CP_MALHAS_ADMIN_TEST_DSN` deve apontar exclusivamente a um banco
PostgreSQL descartável local de nome `achetece_cp_malhas_admin_test`.
Executar: `python -m unittest discover -s tests -p 'test_cp_malhas_admin.py' -v`.
A suíte cria somente dados fictícios no banco descartável.
A homologação visual e a integração com o cadastro de teares e a busca
pública constituem etapas posteriores. Não implantar diretamente em produção.
