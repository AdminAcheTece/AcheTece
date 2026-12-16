# CP-GRAT.02 — painel administrativo de gratuidades

## Rota
`/admin/gratuidades`, protegida pelo mesmo mecanismo de autenticação administrativa já utilizado em `/admin/empresas`.

## Indicadores
- Total de gratuidades registradas.
- Períodos vigentes.
- Períodos que vencem em até sete dias.
- Períodos encerrados.

## Pesquisa e filtros
Pesquisa por nome, apelido e e-mail da malharia. Filtros por todas, vigentes, vencendo em até sete dias e encerradas.

## Segurança
O painel é somente leitura: não concede, estende, suspende nem reativa períodos. A concessão permanece vinculada ao cadastro promocional concluído; o vencimento decorre do timestamp gravado.
