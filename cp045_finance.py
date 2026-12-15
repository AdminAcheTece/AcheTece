"""Domínio CP045 isolado. Entradas internas já verificadas, nunca payloads HTTP."""

from calendar import monthrange
from datetime import timedelta
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

BR = ZoneInfo("America/Sao_Paulo")
DIA = timedelta(days=1)


def mes(inicio, n):
    """Sempre ancorado na adesão, inclusive depois de fevereiro."""
    inicio = inicio.astimezone(BR)
    ano, m = divmod(inicio.month - 1 + n, 12)
    ano += inicio.year
    return inicio.replace(
        year=ano, month=m + 1, day=min(inicio.day, monthrange(ano, m + 1)[1])
    )


def _elegivel(q, cnpj, empresa):
    # Serializa inclusive tentativas com outro CNPJ para a mesma empresa.
    q.execute("SELECT pg_advisory_xact_lock(450732,%s::integer)", (empresa,))
    registro = q.execute(
        """
        SELECT verificada_em,valida_ate FROM cp045_fin.elegibilidade WHERE cnpj=%s AND empresa_id=%s
        AND NOT ja_pagou AND NOT ja_usou
        FOR UPDATE""",
        (cnpj, empresa),
    ).fetchone()
    agora = _agora(q)
    if not registro or not registro["verificada_em"] <= agora < registro["valida_ate"]:
        raise ValueError("Histórico desconhecido, vencido ou impeditivo")
    if q.execute(
        """SELECT 1 FROM cp045_fin.elegibilidade
            WHERE empresa_id=%s AND cnpj<>%s AND (ja_pagou OR ja_usou)
            UNION ALL SELECT 1 FROM public.campanhas_adesoes
            WHERE empresa_id=%s AND cnpj<>%s AND
            (confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao'))
            LIMIT 1""",
        (empresa, cnpj, empresa, cnpj),
    ).fetchone():
        raise ValueError("Empresa com histórico impeditivo ou reserva em andamento")
    return agora


def reservar(db, campanha, empresa, cnpj, referencia):
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        q.execute(
            "SELECT id FROM public.campanhas_promocionais WHERE id=%s FOR UPDATE",
            (campanha,),
        )
        agora = _elegivel(q, cnpj, empresa)
        vaga = q.execute(
            """
            SELECT numero FROM public.campanhas_vagas v WHERE campanha_id=%s
            AND NOT EXISTS (SELECT FROM public.campanhas_adesoes a
              WHERE (a.campanha_id,a.vaga_numero)=(v.campanha_id,v.numero)
              AND (confirmada_em IS NOT NULL OR status IN
              ('reservada','aguardando_provedor','reconciliacao')))
            ORDER BY numero LIMIT 1""",
            (campanha,),
        ).fetchone()
        if not vaga:
            raise ValueError("Sem vagas")
        return q.execute(
            """
            INSERT INTO public.campanhas_adesoes
            (campanha_id,vaga_numero,empresa_id,cnpj,referencia_externa,criado_em,reserva_expira_em)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id,reserva_expira_em""",
            (
                campanha,
                vaga["numero"],
                empresa,
                cnpj,
                referencia,
                agora,
                agora + timedelta(minutes=30),
            ),
        ).fetchone()


def encaminhar(db, adesao):
    """Antes do contato externo. Não repetir criação quando o resultado for incerto."""
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        dados = q.execute(
            "SELECT cnpj,empresa_id FROM public.campanhas_adesoes WHERE id=%s AND status='reservada' FOR UPDATE",
            (adesao,),
        ).fetchone()
        if not dados:
            raise ValueError("Reserva indisponível")
        _elegivel(q, dados["cnpj"], dados["empresa_id"])
        row = db.execute(
            """UPDATE public.campanhas_adesoes SET status='aguardando_provedor'
            WHERE id=%s AND status='reservada' AND reserva_expira_em>clock_timestamp()
            RETURNING referencia_externa""",
            (adesao,),
        ).fetchone()
        if not row:
            raise ValueError("Reserva expirada ou já encaminhada")
        return row[0]


def conciliar_expiradas(db):
    """A rotina cp043_expire_reservations continua tratando as reservas sem contato."""
    with db.transaction():
        return db.execute("""
            WITH pendentes AS (
                UPDATE public.campanhas_adesoes SET status='reconciliacao'
                WHERE status='aguardando_provedor' AND reserva_expira_em<=clock_timestamp()
                RETURNING id,campanha_id)
            INSERT INTO public.campanhas_eventos(campanha_id,adesao_id,tipo,origem,chave_idempotencia)
            SELECT campanha_id,id,'conciliar_autorizacao','sistema','cp045:conciliar:'||id
            FROM pendentes""").rowcount


def _avisar(q, aid, ciclo, **avisos):
    for tipo, data in avisos.items():
        q.execute(
            """INSERT INTO cp045_fin.aviso(adesao,ciclo,tipo,programado)
                     VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (aid, ciclo, tipo, data),
        )


def _entrega(q, chave, original):
    q.execute(
        """INSERT INTO cp045_fin.entrega(chave,evento) VALUES (%s,%s)
                 ON CONFLICT (chave) DO NOTHING""",
        (chave, original),
    )
    if not q.execute(
        "SELECT 1 FROM cp045_fin.entrega WHERE chave=%s AND evento=%s",
        (chave, original),
    ).fetchone():
        raise ValueError("Identificador de entrega já associado a outro evento")


def prazo_180(inicio, fim):
    """Tolera até um segundo de atraso, sem antecipação."""
    esperado = inicio.astimezone(BR) + 180 * DIA
    return (
        fim.tzinfo is not None
        and fim.astimezone(BR).date() == esperado.date()
        and 0 <= (fim - esperado).total_seconds() <= 1
    )


def vencimento(c, pagos):
    # O contrato de meses mantém a âncora original, inclusive nos dias 29 a 31.
    if c["fim_gratis"] == mes(c["inicio"], c["meses_gratis"]):
        return mes(c["inicio"], c["meses_gratis"] + pagos)
    return mes(c["fim_gratis"], pagos)


def confirmar(db, adesao, assinatura, aceite, chave, instante, *, fim_dias=None):
    """Após autorização verificada pelo adaptador. Aceite identifica a prova versionada."""
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        a = q.execute(
            """
            SELECT a.*,c.meses_gratis,c.mensalidade_centavos
            FROM public.campanhas_adesoes a JOIN public.campanhas_promocionais c
            ON c.id=a.campanha_id WHERE a.id=%s FOR UPDATE OF a""",
            (adesao,),
        ).fetchone()
        if not a or instante.tzinfo is None:
            raise ValueError("Adesão ou instante inválido")
        if a["confirmada_em"]:
            original = q.execute(
                """SELECT chave FROM cp045_fin.contrato c JOIN cp045_fin.evento e
                USING(adesao) WHERE adesao=%s AND assinatura=%s AND aceite=%s
                AND inicio=%s AND tipo='autorizada'""",
                (adesao, assinatura, aceite, instante),
            ).fetchone()
            if original:
                _entrega(q, chave, original["chave"])
                return False
            raise ValueError("Conferir autorização divergente")
        agora = _elegivel(q, a["cnpj"], a["empresa_id"])
        if not (
            a["status"] == "aguardando_provedor"
            and a["criado_em"] <= instante <= agora < a["reserva_expira_em"]
        ):
            raise ValueError("Autorização fora da reserva, conciliar")
        fim = mes(instante, a["meses_gratis"])
        if fim_dias is not None:
            if not (
                a["meses_gratis"] == 6
                and prazo_180(instante, fim_dias)
                and q.execute(
                    """SELECT 1 FROM cp045_fin.intencao
                        WHERE adesao=%s AND aceite=%s AND calendario='dias180'""",
                    (adesao, aceite),
                ).fetchone()
            ):
                raise ValueError("Calendário sem aceite compatível")
            fim = fim_dias.astimezone(BR)
        q.execute(
            """UPDATE public.campanhas_adesoes SET status='autorizada',
            mp_assinatura_id=%s,confirmada_em=%s,gratuidade_inicio_em=%s,
            gratuidade_fim_em=%s WHERE id=%s""",
            (assinatura, instante, instante, fim, adesao),
        )
        q.execute(
            "INSERT INTO cp045_fin.contrato VALUES (%s,%s,%s,%s,%s,%s)",
            (adesao, assinatura, instante, fim, a["mensalidade_centavos"], aceite),
        )
        q.execute(
            """INSERT INTO cp045_fin.evento(chave,adesao,ciclo,tipo,instante)
                     VALUES (%s,%s,0,'autorizada',%s)""",
            (chave, adesao, instante),
        )
        _entrega(q, chave, chave)
        _avisar(q, adesao, 0, adesao=instante)
        _avisar(
            q,
            adesao,
            0,
            fim_15=fim - 15 * DIA,
            fim_7=fim - 7 * DIA,
            primeira_1=fim - DIA,
        )
        return True


def _ler(q, assinatura):
    c = q.execute(
        """SELECT f.*,p.meses_gratis FROM cp045_fin.contrato f
        JOIN public.campanhas_adesoes a ON a.id=f.adesao
        JOIN public.campanhas_promocionais p ON p.id=a.campanha_id
        WHERE assinatura=%s FOR UPDATE OF f""",
        (assinatura,),
    ).fetchone()
    if not c:
        raise ValueError("Assinatura desconhecida")
    eventos = q.execute(
        "SELECT * FROM cp045_fin.evento WHERE adesao=%s", (c["adesao"],)
    ).fetchall()
    return c, eventos


def _estado(c, eventos, agora):
    pagos = sum(e["tipo"] == "aprovada" for e in eventos)
    ate = vencimento(c, pagos)
    falha = min(
        (
            e["instante"].astimezone(BR)
            for e in eventos
            if e["tipo"] == "recusada" and e["ciclo"] == pagos + 1
        ),
        default=None,
    )
    tipos = {e["tipo"] for e in eventos}
    if tipos & {"estornada", "contestada"}:
        return "conciliar", ate, falha, pagos
    if "cancelada" in tipos:
        return "cancelada", ate, falha, pagos
    if falha:
        estado = (
            "cancelar"
            if agora >= falha + 30 * DIA
            else "suspensa"
            if agora >= falha + 5 * DIA
            else "tolerancia"
        )
        return estado, falha + 5 * DIA, falha, pagos
    return (
        ("paga" if pagos else "gratuita") if agora < ate else "aguardando",
        ate,
        None,
        pagos,
    )


def situacao(db, assinatura, agora):
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        c, eventos = _ler(q, assinatura)
        estado, ate, _, pagos = _estado(c, eventos, agora)
        return {
            "estado": estado,
            "acesso": c["inicio"] <= agora < ate and estado != "conciliar",
            "ate": ate,
            "pagas": pagos,
        }


def _agora(q):
    return q.execute("SELECT clock_timestamp() AS t").fetchone()["t"]


def registrar(
    db,
    assinatura,
    chave,
    tipo,
    instante,
    *,
    ciclo=0,
    pagamento=None,
    centavos=None,
    moeda="BRL",
):
    """Aplica evento confirmado. Divergências exigem conciliação antes de repetir."""
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        c, eventos = _ler(q, assinatura)
        a = c["adesao"]
        agora = _agora(q)
        if (
            moeda != "BRL"
            or instante.tzinfo is None
            or not c["inicio"] <= instante <= agora
        ):
            raise ValueError("Moeda ou data inválida")
        if tipo == "cancelada":
            if ciclo or pagamento is not None or centavos is not None:
                raise ValueError("Cancelamento inválido")
        elif (
            tipo not in ("aprovada", "recusada", "estornada", "contestada")
            or type(ciclo) is not int
            or ciclo < 1
            or not pagamento
            or type(centavos) is not int
            or centavos != c["centavos"]
        ):
            raise ValueError("Pagamento divergente")
        for e in eventos:
            mesmo = (e["tipo"], e["pagamento"]) == (tipo, pagamento)
            if e["chave"] == chave or mesmo:
                if mesmo and (e["ciclo"], e["instante"]) == (ciclo, instante):
                    _entrega(q, chave, e["chave"])
                    return False
                raise ValueError("Evento conflitante")
        estado, _, falha, pagos = _estado(c, eventos, agora)
        if tipo in ("estornada", "contestada"):
            if not any(
                e["tipo"] == "aprovada"
                and e["pagamento"] == pagamento
                and e["instante"] <= instante
                for e in eventos
            ):
                raise ValueError("Conferir pagamento original")
        elif tipo != "cancelada":
            limite = vencimento(c, pagos)
            if (
                estado in ("cancelar", "cancelada", "conciliar")
                or ciclo != pagos + 1
                or instante < limite
                or (falha and instante < falha)
            ):
                raise ValueError("Compensação fora do ciclo, conciliar")
        if tipo == "cancelada" and any(e["instante"] > instante for e in eventos):
            raise ValueError("Cancelamento retroativo exige conciliação")
        if pagamento:
            q.execute(
                """INSERT INTO cp045_fin.tentativa VALUES (%s,%s,%s)
                         ON CONFLICT DO NOTHING""",
                (pagamento, a, ciclo),
            )
        q.execute(
            """INSERT INTO cp045_fin.evento
            (chave,adesao,ciclo,tipo,instante,pagamento,centavos)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (chave, a, ciclo, tipo, instante, pagamento, centavos),
        )
        _entrega(q, chave, chave)
        if tipo == "recusada":
            t = instante.astimezone(BR)
            _avisar(
                q,
                a,
                ciclo,
                recusa=t,
                suspensao_1=t + 4 * DIA,
                suspensao=t + 5 * DIA,
                cancelamento_5=t + 25 * DIA,
            )
        elif tipo == "aprovada":
            q.execute(
                """UPDATE public.campanhas_adesoes SET status='paga'
                         WHERE id=%s AND status='autorizada'""",
                (a,),
            )
            _avisar(q, a, ciclo, aprovacao=instante)
            if falha:
                q.execute(
                    """UPDATE cp045_fin.aviso SET estado='cancelado'
                    WHERE adesao=%s AND ciclo=%s AND estado='pendente'
                    AND tipo IN ('suspensao_1','suspensao','cancelamento_5')""",
                    (a, ciclo),
                )
                _avisar(q, a, ciclo, regularizacao=instante)
        elif tipo == "cancelada":
            q.execute(
                "UPDATE public.campanhas_adesoes SET status='cancelada' WHERE id=%s",
                (a,),
            )
            q.execute(
                """UPDATE cp045_fin.aviso SET estado='cancelado'
                WHERE adesao=%s AND estado='pendente' AND tipo IN
                ('fim_15','fim_7','primeira_1','suspensao_1','suspensao','cancelamento_5')""",
                (a,),
            )
            _avisar(q, a, 0, cancelamento=instante)
        return True
