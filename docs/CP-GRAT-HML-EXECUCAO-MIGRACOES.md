# Execução das migrações CP-GRAT no HML

## Banco autorizado
O pacote SQL contém uma trava obrigatória:

`current_database() = 'achetece_release_v1_test'`

Se for executado em qualquer outro banco, a primeira instrução interrompe a execução antes de alterar dados ou estrutura.

## Arquivo consolidado
`sql730/CP-GRAT-HML-APLICAR.sql`

O arquivo aplica, nesta ordem:
1. `009_cp_gratuidade_90d`
2. `010_cp_gratuidade_notificacoes`
3. `011_cp_gratuidade_inicio_pago`

As três migrações são aditivas e idempotentes. Cada uma possui transação própria; se uma etapa falhar, as anteriores permanecem registradas e podem ser reexecutadas com segurança.

## Como executar
No painel Render, abra o banco de homologação cujo nome é `achetece_release_v1_test`, acesse a conexão PSQL e execute o conteúdo do arquivo consolidado. Alternativamente, em um terminal com `psql` e a URL de conexão interna obtida no próprio Render:

```bash
psql "$INTERNAL_DATABASE_URL" -v ON_ERROR_STOP=1 -f sql730/CP-GRAT-HML-APLICAR.sql
```

Não envie a URL de conexão ou senha para o chat.

## Verificação após a execução
Execute no mesmo banco:

```sql
SELECT version, description, applied_at
FROM public.cp045_schema_migrations
WHERE version IN (
  '009_cp_gratuidade_90d',
  '010_cp_gratuidade_notificacoes',
  '011_cp_gratuidade_inicio_pago'
)
ORDER BY version;
```

A consulta deve retornar exatamente as três versões.

Confirme também a existência dos campos:
- `empresa.acesso_gratuito_inicio_em`
- `empresa.acesso_gratuito_ate`
- `empresa.acesso_gratuito_concedido_por`
- `empresa.acesso_gratuito_origem`
- `empresa.assinatura_inicio_em`
- `billing_intent.scheduled_start_at`

E da tabela `public.cp_gratuidade_lembrete`.

## Depois das migrações
Não habilite ainda `ACHETECE_GRATUIDADE_90D_ENABLED`. Primeiro é necessário validar o schema e preparar o deploy controlado do serviço de homologação.
