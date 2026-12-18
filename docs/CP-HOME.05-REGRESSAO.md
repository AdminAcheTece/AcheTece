# CP-HOME.05 — Regressão funcional da Home 2.0

Data: 18/12/2026. Branch: feature/cp-home-visual-2.
Referência produtiva: 573c7d3aae3c316afbf22fe7ddb1e75cb94305f0.
Candidato visual auditado: f97af039d6d147ac44aefebde50baa7c3ec9eb68.

## Método e proteção

- 140 arquivos relevantes de código, templates, testes e ativos recuperados e conferidos por SHA de blob.
- O diff completo do candidato visual contra a referência produtiva contém dez arquivos de apresentação e testes; nenhum backend, integração, migração, ambiente ou página funcional foi modificado.
- As duas cópias foram executadas em Python 3.12 com dependências do requirements.txt e bancos SQLite temporários e PostgreSQL 16.2 local, apenas em loopback. Os bancos foram descartados ao final; testes HTTP usaram Flask test_client, sem listener HTTP real.
- Credenciais fictícias e ambiente limpo; chamadas de rede Python bloqueadas por audit hook; zero tentativas externas registradas. Mercado Pago, webhooks de pagamento e e-mails exercitados por simulação local, sem cobrar ou enviar.
- Nenhum PR/merge, deploy, alteração de Render, banco de produção ou ambiente de homologação.

## Resultado

| Suíte | Referência | Home 2.0 |
|---|---:|---:|
| test_ux2_admin | 18 | 18 |
| CP045 production gate | 33 | 33 |
| CP045 app integration contract | 6 | 6 |
| CP043 integration gate | 7 | 7 |
| CP043 repository contract | 10 | 10 |
| CP043 login/CSRF | 9 | 9 |
| ED02 safety (validação local somente) | 10 | 10 |
| CP-GUIA rota/PDF | 1 | 1 |
| Publico UX2, PostgreSQL local | 2 | 2 |
| CP-HOME templates | — | 8 |
| CP-HOME HTTP Flask real | — | 5 |
| **Total** | **96** | **109** |

Contagem por método de teste; subtestes não contados separadamente. As 96 verificações compartilhadas passaram com a mesma asserção de preço corrigida, aplicada temporariamente à cópia de referência só para comparação. O conjunto de 13 testes específicos da Home passou também. Testes aprovados em execução local, não checks de GitHub Actions.

Cobertura: cadastro completo/incompleto, 90 dias de gratuidade, notificações e idempotência, checkout mensal/anual, aprovação simulada, divergência de recebedor/comprador/valor/moeda, webhook duplicado, rotas administrativas protegidas, filtros e CSV públicos, paginação, elegibilidade/visibilidade, busca por código da malharia e do tear, perfil, modal/rota de identificação, painel, guia, destinos e isolamento de estilos. A cobertura é limitada aos cenários das suítes executadas.

## Achado e correção exclusivamente de teste

A suíte pública original falhou em dois subtestes de um único método, **tanto na referência como no candidato**, pois procurava o trecho com capitalização mista enquanto o banner exibe ECONOMIA DE 15%. Os preços e a condição de desconto foram confirmados em ambas as versões, inclusive por uma verificação independente de quatro cenários. Corrigida somente a asserção da suíte: comparação com casefold(). A página comercial, o cálculo e o checkout não foram alterados. As duas suítes públicas foram repetidas e passaram 2/2.

## Limites e recomendação

Não foram realizados pagamentos reais nem chamadas aos provedores, nem testes integrados contra os bancos Render. A suíte histórica CP045 que requer PostgreSQL 18 e suas migrações reais não foi integralmente executada em PostgreSQL 16.2; os testes unitários de gate/contrato e segurança passaram. Testes antigos que exigem acesso à homologação externa não foram executados; suas verificações de bloqueio rodaram localmente. A CP-HOME.06 deve homologar a aplicação num ambiente isolado, confirmar as rotas e os recursos reais, preservar dados/configurações e não autorizar publicação até a aprovação.
