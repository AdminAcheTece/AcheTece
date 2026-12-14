# CP045-PRD.7.16 — Preparação administrativa

**Estado em 14/12/2026 — aguardando prova de restauração produtiva.** Este pacote só verifica pré-condições. Não executa migrações. Manter campanhas, provedor e adesões desligados e Auto-Deploy em Off.

## Recuperação antes da mudança

1. Confirmar no Render a instância de origem, data e hora UTC, janela PITR vigente e exportação disponível. Não usar como ponto anterior à mudança uma data fora da janela atual. Guardar identificadores e resultados em registro privado.
2. Mediante autorização para custo e tratamento dos dados, restaurar em instância nova protegida. Não conectar o site, provedores ou workers à cópia. Restringir o acesso de rede desde a criação. Não carregar o arquivo no GitHub, no chat ou no banco compartilhado de testes.
3. Comparar esquema, contagens, sequências, proprietários, privilégios e consistência financeira com a referência do instante restaurado. Registrar duração, diferença temporal e divergências. Se a recuperação for por exportação lógica, verificar também os papéis globais. Não presumir que o arquivo os recrie.
4. Só liberar a janela se o responsável aceitar a perda máxima potencial e o tempo de recuperação medidos. Planejar a remoção autorizada da cópia e registrar a conclusão.

## Conferência administrativa

- Confirmar no painel o identificador da instância de produção e o endpoint privado. O nome lógico sozinho também pode existir em uma cópia. Conferir o destino sem imprimir a URL. Usar sessão TLS do proprietário administrativo e manter credenciais fora dos logs e do serviço web.
- Usar os SQL do commit f3e57b020002ea697c6af95cbfad8cb4134360c5. A partir da raiz, conferir com `sha256sum -c ops/CP045-PRD-7-16/manifest.sha256` nesta branch operacional. Os quatro hashes precisam coincidir.
- Rodar [preflight.sql](preflight.sql) em leitura na mesma conexão que executaria a mudança. Exigir uma linha e todas as 13 condições verdadeiras. Resultado negativo ou nulo exige interrupção. A consulta não bloqueia por si só um operador que execute SQL manualmente.
- Impedir execuções concorrentes. Reconfirmar versão ativa e ponto de retorno imediatamente antes da janela. Não prosseguir em caso de mudanças, bloqueios ou divergências.

## Sequência para janela autorizada

Aplicar um arquivo por vez com interrupção no primeiro erro, limite de espera de trava de 3 segundos e limite por instrução de 60 segundos. Os scripts possuem transações próprias. Não executar scripts da pasta tests em produção.

| Ordem | Conferência após confirmação da transação |
| --- | --- |
| 001 | Cinco tabelas de campanhas, funções, gatilhos e versão 001 no histórico |
| 002 | Versão 002, proprietário sem login, operador dedicado, associações administrativas conforme política homologada |
| 003 | Versão 003, privilégios efetivos de objetos e sequências, nenhuma alteração indevida de permissões compartilhadas |
| 004 | Leitura do operador em empresa restrita a id, nome e apelido, sem escrita. Registrar hash, instante UTC e resultado separadamente. O arquivo não grava versão 004 no histórico. |

Se falhar, manter campanhas desligadas. Conferir a última transação efetivada e reconciliar antes de retomar. Não repetir o lote, apagar objetos ou restaurar sobre a origem. Reverter a aplicação não desfaz SQL já confirmado. Tratar configuração da senha do operador e ativação do painel como operações posteriores.

## Evidência do ensaio

Em PostgreSQL local descartável, com dados sintéticos, a versão publicada iniciou com campanhas desligadas. A exportação de diretório compactada foi restaurada em outro cluster antes da migração. A comparação das tabelas e sequências passou. O verificador rejeitou o perfil incorreto e o estado já migrado. As quatro etapas e os sete testes do modo desligado passaram. TLS foi verificado na consulta de pré-condições. Os utilitários locais de cópia e aplicação SQL usaram loopback sem TLS. Este ensaio não valida o conteúdo do backup real.
