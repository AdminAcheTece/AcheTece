"""Regras puras de lembretes CP-GRAT; datas UTC sem timezone."""
from zoneinfo import ZoneInfo
from datetime import timezone

def eventos_gratuidade(agora, fim, paga_ativa, status, inicio_pago, fim_pago):
    if fim is None:
        return []
    # Não solicitar contratação se uma vigência já paga cobre o fim do teste.
    cobertura = (
        (status or '').strip().lower() == 'ativo'
        and fim_pago is not None and fim_pago > max(agora, fim)
        and (inicio_pago is None or inicio_pago <= fim)
    )
    if paga_ativa or cobertura:
        return []
    if agora >= fim:
        return [('expirada', 'Seu período gratuito foi encerrado',
                 'Seu período gratuito terminou. A publicação dos teares está suspensa até a contratação de um plano mensal ou anual.')]
    zona = ZoneInfo('America/Sao_Paulo')
    dias = (fim.replace(tzinfo=timezone.utc).astimezone(zona).date()
            - agora.replace(tzinfo=timezone.utc).astimezone(zona).date()).days
    if dias == 7:
        return [('7d', 'Sua gratuidade termina em 7 dias',
                 'Seu período gratuito do AcheTece termina em 7 dias. Consulte os planos mensal e anual no seu painel.')]
    if dias == 1:
        return [('1d', 'Sua gratuidade termina amanhã',
                 'Seu período gratuito termina amanhã. Escolha seu plano mensal ou anual para manter seus teares publicados.')]
    return []
