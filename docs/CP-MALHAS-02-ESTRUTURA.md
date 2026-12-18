# CP-MALHAS.02 — Catálogo centralizado de tipos de malhas
Data: 18/12/2026. Base: main, commit 4a3d14543e8dbdb8fa4227c867802fc6068bc642 (Home 2.0).
Catálogo inicial homologado pelo responsável na CP-MALHAS.01.

## Escopo técnico

- `public.tipos_malhas`: ID estável, nome (até 100 caracteres), status ativo e timestamp de criação.
- `public.teares_tipos_malhas`: relação N:N; chave primária composta (tear_id, tipo_malha_id), índice reverso (tipo_malha_id, tear_id).
- FK tear_id aponta para `public.tear(id)`, com remoção em cascata **apenas dos vínculos** quando o tear é excluído.
- FK tipo_malha_id restringe exclusão física de um tipo já associado; desativação preserva vínculos.
- Índice único impede duplicatas por caixa/acento português/normalização Unicode; a grafia cadastrada é preservada. Não aceita nome vazio, espaços periféricos ou duplicados, nem caracteres de controle.
- A semente é inserida uma só vez (24 nomes ativos). Reexecução reconhece os objetos da migração e não recria, renomeia, reativa ou sobrescreve o catálogo. Se as tabelas já existirem sem as marcas da migração, a operação aborta.
- As tabelas existentes `empresa`, `tear` e demais objetos, configurações, autenticação, pagamentos, gratuidades e elegibilidade pública não são alterados. Não há atribuição automática de malhas aos teares antigos.
- Exclusivamente migração aditiva, isolada das versões numeradas CP045/CP-GRAT. Nenhuma migração automática no startup; não concede privilégios ao PUBLIC.

## Implantação posterior (não executada nesta etapa)

1. Auditar banco de homologação, dono das tabelas e permissões efetivas; confirmar que é o ambiente isolado e que o backup/recovery está disponível.
2. Aplicar com a conta da aplicação/migração autorizada em PostgreSQL UTF-8: `psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/cp_malhas_001_catalogo.sql`. Não executar em produção antes da aprovação de publicação.
3. Conferir 24 tipos ativos e ausência de vínculos iniciais; confirmar a existência de tabelas/PK/FKs/índices. Comparar dados anteriores e confirmar que relacionamento permite múltiplas malhas por tear.
4. Em eventual rollback **da aplicação**, a migração aditiva pode permanecer: não excluir tabelas contendo vínculos reais sem backup, auditoria e aprovação específica. Erros durante instalação inicial abortam a transação inteira.
5. CP-MALHAS.03 implementará administração autenticada e tratamento de duplicidade/renomeações. CP-MALHAS.04 implementará as escolhas por tear com autorização do proprietário e IDs ativos; vínculos legados vazios continuarão válidos. CP-MALHAS.05 implementará filtros e apresentação preservando a regra de elegibilidade existente. Não há UI, rota ou alteração de comportamento nesta etapa.

## Validação automatizada

`tests/test_cp_malhas_schema.py` usa exclusivamente banco vazio `achetece_cp_malhas_test` no loopback, a aplicação real, variáveis de ambiente isoladas e dados fictícios. A suite verifica:
1. Duas tabelas, 24 nomes homologados, sem vínculos automáticos.
2. Esquema, dados basais e comportamento da busca/rotas protegidas preservados.
3. Duplicatas por caixa, acento e forma Unicode.
4. Nomes inválidos.
5. Relacionamento N:N, chave e índice de consulta.
6. FKs e rejeição de órfãos.
7. Desativação preserva vínculo, exclusão de tipo associado bloqueada, cascata delimitada ao tear.
8. Reexecução preserva alterações e novas entradas futuras.
9. Instalação incompatível aborta sem mudar catálogo.
10. Nenhum grant ao PUBLIC nos objetos novos.

Resultado local: 10/10 aprovados em PostgreSQL 16.2 descartável, sem tentativas de I/O externo. A instância foi desligada e removida. A produção utiliza PostgreSQL 18; workflow CI dedicado verifica a migração nessa versão com serviço descartável e nenhuma credencial de produção.

## Catálogo homologado
Canelado; Dry; Interlock; Jacquard; Listrado; Malhão; Meia malha; Meia malha com elastano; Moletinho; Moletom; Moletom 3 cabos; Neoprene; Piquet; Plush; Ponto Roma; Ribana; Ribana com elastano; Sarja de malha; Suedine; Suplex; Tela; Tricot; Tweed de malha; Viscolycra.
