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

## Execução controlada no HML
O serviço `achetece-assinaturas-hml` possui um executor temporário protegido no bootstrap. Ele somente executa quando `ACHETECE_CP_GRAT_HML_MIGRATIONS_APPLY=1` e todas as condições abaixo coincidem:
- `ACHETECE_BILLING_ENV=sandbox`;
- `ACHETECE_HML_EXPECTED_DB_NAME=achetece_release_v1_test`;
- `ACHETECE_BILLING_CALLBACK_BASE_URL=https://achetece-assinaturas-hml.onrender.com`;
- `ACHETECE_BILLING_V1_ENABLED` habilitado;
- `ACHETECE_MP_TEST_TOKEN_CONFIRMED=1`;
- o banco efetivamente conectado é `achetece_release_v1_test`.

O executor usa advisory lock, verifica a migração-base 008, aplica somente versões ausentes e valida o resultado. Os arquivos SQL individuais e o pacote consolidado permanecem disponíveis para execução manual de contingência. O executor não habilita a gratuidade; a flag `ACHETECE_GRATUIDADE_90D_ENABLED` permanece desligada até a homologação funcional.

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
