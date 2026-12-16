"""Regressões do painel administrativo em banco descartável local."""

import csv
from datetime import UTC, datetime, timedelta
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock


class AdminUX2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = tempfile.TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        env = {
            'SQLALCHEMY_DATABASE_URI': f'sqlite:///{pasta.name}/admin.sqlite',
            'SECRET_KEY': 'teste-local-admin',
            'ADMIN_EMAIL': 'admin@example.invalid',
            'ADMIN_PASSWORD_HASH': 'verificado-no-teste-de-login',
        }
        nome = 'achetece_admin_test_app'
        spec = importlib.util.spec_from_file_location(nome, Path(__file__).with_name('main.py'))
        cls.app_module = importlib.util.module_from_spec(spec)
        sys.modules[nome] = cls.app_module
        cls.addClassCleanup(sys.modules.pop, nome, None)
        with patch.dict(os.environ, env, clear=True):
            spec.loader.exec_module(cls.app_module)
        cls.app_module.app.config.update(TESTING=True, SESSION_COOKIE_DOMAIN=None)
        cls.app_module._BOOTSTRAP_DONE = True
        cls.app_module._ANALYTICS_READY = True

    def setUp(self):
        self._mp_test_env = patch.dict(os.environ, {
            "ACHETECE_BILLING_ENV": "sandbox",
            "ACHETECE_HML_EXPECTED_DB_NAME": "achetece_release_v1_test",
            "ACHETECE_MP_TEST_TOKEN_CONFIRMED": "1",
            "ACHETECE_HML_TEST_BUYER_USER_ID": "990001",
            "MP_COLLECTOR_ID": "880001",
            "ACHETECE_MP_ACCESS_TOKEN": "TEST_ACHETECE_TOKEN",
        })
        self._mp_test_env.start()
        self.addCleanup(self._mp_test_env.stop)
        m = self.app_module
        self.client = m.app.test_client()
        with m.app.app_context():
            m.db.drop_all()
            m.db.create_all()
            primeira = m.Empresa(
                nome='=SUM(2+2)', apelido='Fábrica Especial', email='teste-especial@example.invalid',
                senha='hash de teste', estado='SC', cidade='Jaraguá do Sul',
                plano='anual', status_pagamento='ativo',
                data_pagamento=datetime.now(UTC).replace(tzinfo=None),
            )
            outras = [
                m.Empresa(nome=f'Empresa {i:02}', email=f'i{i}@example.invalid',
                          senha='hash de teste', status_pagamento='pendente', estado='PR')
                for i in range(12)
            ]
            ultima = m.Empresa(nome='Z Malharia Remota', email='alvo@example.invalid', senha='hash de teste')
            m.db.session.add_all([primeira, *outras, ultima])
            m.db.session.flush()
            self.empresa_id = primeira.id
            self.gratuidade_empresa_id = ultima.id
            m.db.session.add_all([
                m.Tear(
                    marca='Marca', modelo='Modelo', tipo='MONO', finura=28,
                    diametro=30, alimentadores=90, elastano='Não', empresa_id=primeira.id,
                ),
                m.Tear(
                    marca='Mayer', modelo='Relanit', tipo='MONO', finura=28,
                    diametro=30, alimentadores=90, elastano='Não', empresa_id=ultima.id,
                ),
            ])
            m.db.session.commit()

    def autenticar(self):
        with self.client.session_transaction() as sessao:
            sessao['admin_email'] = self.app_module.ADMIN_EMAIL
            sessao['admin_auth_version'] = 'v2'

    def test_painel_gratuidades_exige_admin_e_filtra_vigentes_vencimentos_e_historico(self):
        m = self.app_module
        agora = datetime.now(UTC)
        with m.app.app_context():
            vigentes = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            vigentes.acesso_gratuito_ate = agora + timedelta(days=30)
            vigentes.acesso_gratuito_concedido_em = agora - timedelta(days=60)
            vigentes.acesso_gratuito_concedido_por = 'sistema:LANCAMENTO90'
            vigentes.acesso_gratuito_origem = 'LANCAMENTO90'

            proxima = m.db.session.get(m.Empresa, self.empresa_id)
            proxima.acesso_gratuito_ate = agora + timedelta(days=3)
            proxima.acesso_gratuito_concedido_em = agora - timedelta(days=87)
            proxima.acesso_gratuito_concedido_por = 'sistema:LANCAMENTO90'
            proxima.acesso_gratuito_origem = 'LANCAMENTO90'

            encerrada = m.Empresa(
                nome='Malharia Gratuidade Encerrada',
                apelido='Malharia Encerrada',
                email='encerrada@example.invalid',
                senha='hash de teste',
                acesso_gratuito_ate=agora - timedelta(days=1),
                acesso_gratuito_concedido_em=agora - timedelta(days=91),
                acesso_gratuito_concedido_por='sistema:LANCAMENTO90',
                acesso_gratuito_origem='LANCAMENTO90',
            )
            m.db.session.add(encerrada)
            m.db.session.commit()
            encerrada_id = encerrada.id

        self.assertEqual(self.client.get('/admin/gratuidades').status_code, 302)
        self.autenticar()
        geral = self.client.get('/admin/gratuidades')
        self.assertEqual(geral.status_code, 200)
        html = geral.get_data(as_text=True)
        self.assertIn('Gratuidades registradas', html)
        self.assertIn('Vencem nos próximos 7 dias', html)
        self.assertIn('Malharia Encerrada', html)
        self.assertIn('LANCAMENTO90', html)

        apenas_vigentes = self.client.get('/admin/gratuidades?status=vigente')
        self.assertEqual(apenas_vigentes.status_code, 200)
        self.assertIn('Z Malharia Remota', apenas_vigentes.get_data(as_text=True))
        self.assertNotIn('Malharia Encerrada', apenas_vigentes.get_data(as_text=True))

        vencendo = self.client.get('/admin/gratuidades?status=vence_7_dias')
        self.assertEqual(vencendo.status_code, 200)
        self.assertIn('Fábrica Especial', vencendo.get_data(as_text=True))
        self.assertNotIn('Z Malharia Remota', vencendo.get_data(as_text=True))

        historico = self.client.get('/admin/gratuidades?status=encerrada')
        self.assertEqual(historico.status_code, 200)
        self.assertIn('Malharia Encerrada', historico.get_data(as_text=True))
        self.assertNotIn('Z Malharia Remota', historico.get_data(as_text=True))

        busca = self.client.get('/admin/gratuidades?q=encerrada')
        self.assertEqual(busca.status_code, 200)
        self.assertIn('Malharia Encerrada', busca.get_data(as_text=True))
        self.assertNotIn('Z Malharia Remota', busca.get_data(as_text=True))
        pagina_invalida = self.client.get('/admin/gratuidades?pagina=inválida')
        self.assertEqual(pagina_invalida.status_code, 200)

    def test_lembretes_de_gratuidade_criam_aviso_no_portal_e_sao_idempotentes(self):
        m = self.app_module
        agora = datetime.now(UTC)
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            empresa.acesso_gratuito_ate = agora + timedelta(days=7)
            empresa.acesso_gratuito_concedido_em = agora - timedelta(days=83)
            empresa.acesso_gratuito_concedido_por = 'sistema:LANCAMENTO90'
            empresa.acesso_gratuito_origem = 'LANCAMENTO90'
            m.db.session.commit()
            m.app.config['MAIL_SUPPRESS_SEND'] = True

        runner = m.app.test_cli_runner()
        primeira = runner.invoke(args=['enviar-lembretes-gratuidade'])
        self.assertEqual(primeira.exit_code, 0, f"output={primeira.output!r}; exception={primeira.exception!r}")
        self.assertIn('novos=1', primeira.output)
        segunda = runner.invoke(args=['enviar-lembretes-gratuidade'])
        self.assertEqual(segunda.exit_code, 0, segunda.output)
        self.assertIn('novos=0', segunda.output)

        with m.app.app_context():
            total = m.db.session.execute(
                m.text("SELECT COUNT(*) FROM portal_lembrete_gratuidade WHERE empresa_id = :id"),
                {'id': self.gratuidade_empresa_id},
            ).scalar_one()
            status_email = m.db.session.execute(
                m.text("SELECT email_status FROM portal_lembrete_gratuidade WHERE empresa_id = :id"),
                {'id': self.gratuidade_empresa_id},
            ).scalar_one()
            self.assertEqual(total, 1)
            self.assertEqual(status_email, 'enviado')

        with self.client.session_transaction() as sessao:
            sessao['empresa_id'] = self.gratuidade_empresa_id
            sessao['empresa_apelido'] = 'Z Malharia Remota'
        painel = self.client.get('/painel_malharia?secao=notificacoes')
        self.assertEqual(painel.status_code, 200)
        self.assertIn('Avisos de gratuidade', painel.get_data(as_text=True))
        self.assertIn('sua gratuidade AcheTece está próxima do vencimento'.lower(),
                      painel.get_data(as_text=True).lower())

    def test_preferencias_podem_desativar_lembretes_de_gratuidade(self):
        m = self.app_module
        agora = datetime.now(UTC)
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            empresa.acesso_gratuito_ate = agora + timedelta(days=7)
            empresa.acesso_gratuito_concedido_em = agora - timedelta(days=83)
            empresa.acesso_gratuito_concedido_por = 'sistema:LANCAMENTO90'
            empresa.acesso_gratuito_origem = 'LANCAMENTO90'
            m.db.session.commit()
        with self.client.session_transaction() as sessao:
            sessao['empresa_id'] = self.gratuidade_empresa_id
            sessao['portal_csrf'] = 'csrf-teste'
        response = self.client.post('/portal/acao/notificacoes', data={
            'csrf_token': 'csrf-teste', 'tipo': 'preferencias',
            'novos_acessos': 'sim', 'assinatura': 'sim', 'email_acessos': 'sim',
            'email_gratuidade': 'sim',
        })
        self.assertEqual(response.status_code, 302)
        runner = m.app.test_cli_runner()
        resultado = runner.invoke(args=['enviar-lembretes-gratuidade'])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        with m.app.app_context():
            total = m.db.session.execute(
                m.text("SELECT COUNT(*) FROM portal_lembrete_gratuidade WHERE empresa_id = :id"),
                {'id': self.gratuidade_empresa_id},
            ).scalar_one()
            self.assertEqual(total, 0)

    def _iniciar_checkout_mock(self, plano, empresa_id=None):
        empresa_id = empresa_id or self.gratuidade_empresa_id
        m = self.app_module
        sdk = Mock()
        sdk.preference.return_value.create.return_value = {
            "response": {
                "id": f"pref-{plano}",
                "init_point": f"https://checkout.example.invalid/{plano}",
            }
        }
        with self.client.session_transaction() as sessao:
            sessao["empresa_id"] = empresa_id
        with patch.dict("os.environ", {"ACHETECE_MP_ACCESS_TOKEN": "TEST_ACHETECE_TOKEN"}), \
             patch.object(m.mercadopago, "SDK", return_value=sdk):
            response = self.client.get(f"/checkout?plano={plano}")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], f"https://checkout.example.invalid/{plano}")
        payload = sdk.preference.return_value.create.call_args.args[0]
        with m.app.app_context():
            contrato = m.CheckoutContrato.query.filter_by(
                empresa_id=empresa_id,
                plano=plano,
            ).order_by(m.CheckoutContrato.id.desc()).first()
            self.assertIsNotNone(contrato)
            self.assertEqual(payload["external_reference"], contrato.external_reference)
            self.assertEqual(contrato.status, "aguardando_pagamento")
            return contrato, payload

    def test_ciclo_integrado_cadastro_gratuidade_lembrete_checkout_e_pagamento(self):
        m = self.app_module
        empresa_id = self._concluir_cadastro_com_campanha(campanha=True)
        with m.app.app_context():
            m.PLAN_YEARLY = 377.40
            agora = datetime.utcnow()
            empresa = m.db.session.get(m.Empresa, empresa_id)
            empresa.acesso_gratuito_concedido_em = agora - timedelta(days=83)
            empresa.acesso_gratuito_ate = agora + timedelta(days=7)
            empresa.acesso_gratuito_origem = "LANCAMENTO90"
            m.db.session.add(m.Tear(
                marca="Mayer", modelo="Tear Integrado", tipo="MONO",
                finura=28, diametro=30, alimentadores=90,
                elastano="Não", empresa_id=empresa_id,
            ))
            m.db.session.commit()
            m.app.config["MAIL_SUPPRESS_SEND"] = True
            self.assertFalse(
                m.Tear.query.join(m.Empresa).filter(
                    m.Tear.empresa_id == empresa_id, m.empresa_publicavel(),
                ).count() == 0
            )

        # 1) O lembrete é criado antes do fim da gratuidade e sem envio externo real.
        resultado_lembrete = m.app.test_cli_runner().invoke(args=["enviar-lembretes-gratuidade"])
        self.assertEqual(resultado_lembrete.exit_code, 0, resultado_lembrete.exception)
        with m.app.app_context():
            aviso = m.db.session.execute(
                m.text("SELECT COUNT(*) FROM portal_lembrete_gratuidade WHERE empresa_id = :id"),
                {"id": empresa_id},
            ).scalar_one()
            self.assertEqual(aviso, 1)

        # 2) Simula o fim do benefício: o tear deixa de ser publicável até o pagamento.
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, empresa_id)
            empresa.acesso_gratuito_ate = datetime.utcnow() - timedelta(seconds=1)
            m.db.session.commit()
            self.assertEqual(
                m.Tear.query.join(m.Empresa).filter(
                    m.Tear.empresa_id == empresa_id, m.empresa_publicavel(),
                ).count(),
                0,
            )

        # 3) A malharia contrata o plano anual por uma preferência Mercado Pago simulada.
        contrato, payload = self._iniciar_checkout_mock("anual", empresa_id=empresa_id)
        self.assertEqual(payload["items"][0]["unit_price"], 377.40)
        pagamento = {
            "id": "payment-integracao-90d",
            "status": "approved",
            "status_detail": "accredited",
            "external_reference": contrato.external_reference,
            "transaction_amount": 377.40,
            "currency_id": "BRL",
            "collector_id": 880001,
            "live_mode": False,
            "payer": {"id": 990001},
        }
        with m.app.app_context():
            with patch.object(m, "_mp_get_payment", return_value=pagamento), patch.object(m, "_send_email"):
                confirmado = m._processar_pagamento("payment-integracao-90d")
            self.assertTrue(confirmado["ativou"])
            empresa = m.db.session.get(m.Empresa, empresa_id)
            self.assertEqual(empresa.plano, "anual")
            self.assertEqual(empresa.status_pagamento, "ativo")
            self.assertTrue(empresa.assinatura_ativa)
            self.assertEqual(
                m.Tear.query.join(m.Empresa).filter(
                    m.Tear.empresa_id == empresa_id, m.empresa_publicavel(),
                ).count(),
                1,
            )

    def test_checkout_nao_usa_token_generico_ou_de_terceiro(self):
        m = self.app_module
        with self.client.session_transaction() as sessao:
            sessao["empresa_id"] = self.gratuidade_empresa_id
        with patch.dict("os.environ", {"MP_ACCESS_TOKEN": "TOKEN_LEGADO_NAO_UTILIZAR"}, clear=True):
            with patch.object(m.mercadopago, "SDK") as sdk:
                response = self.client.get("/checkout?plano=mensal")
        self.assertEqual(response.status_code, 503)
        sdk.assert_not_called()
        with m.app.app_context():
            contrato = m.CheckoutContrato.query.filter_by(
                empresa_id=self.gratuidade_empresa_id,
                status="configuracao_pendente",
            ).first()
            self.assertIsNotNone(contrato)

    def test_checkout_mensal_e_anual_criam_contrato_com_valor_e_plano_corretos(self):
        m = self.app_module
        with m.app.app_context():
            m.PLAN_MONTHLY = 37.00
            m.PLAN_YEARLY = 377.40
        mensal, payload_mensal = self._iniciar_checkout_mock("mensal")
        anual, payload_anual = self._iniciar_checkout_mock("anual")
        self.assertEqual(float(mensal.valor), 37.00)
        self.assertEqual(float(anual.valor), 377.40)
        self.assertEqual(payload_mensal["items"][0]["unit_price"], 37.00)
        self.assertEqual(payload_anual["items"][0]["unit_price"], 377.40)
        self.assertEqual(m._parse_empresa_id_from_external_reference(anual.external_reference), self.gratuidade_empresa_id)
        self.assertEqual(m._parse_plano_from_external_reference(anual.external_reference), "anual")

    def test_pagamento_aprovado_inicia_plano_apos_gratuidade_e_webhook_duplicado_nao_estende(self):
        m = self.app_module
        with m.app.app_context():
            m.PLAN_MONTHLY = 37.00
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            agora = datetime.utcnow()
            fim_gratuidade = agora + timedelta(days=20)
            empresa.acesso_gratuito_ate = fim_gratuidade
            empresa.acesso_gratuito_concedido_em = agora - timedelta(days=70)
            empresa.acesso_gratuito_origem = "LANCAMENTO90"
            m.db.session.commit()
        contrato, _ = self._iniciar_checkout_mock("mensal")
        pagamento = {
            "id": "payment-contract-001",
            "status": "approved",
            "status_detail": "accredited",
            "external_reference": contrato.external_reference,
            "transaction_amount": 37.00,
            "currency_id": "BRL",
            "collector_id": 880001,
            "live_mode": False,
            "payer": {"id": 990001},
        }
        with m.app.app_context():
            with patch.object(m, "_mp_get_payment", return_value=pagamento), patch.object(m, "_send_email"):
                resultado = m._processar_pagamento("payment-contract-001")
        self.assertTrue(resultado["ativou"])
        self.assertEqual(resultado["plano"], "mensal")
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            inicio_gravado = m.Empresa._utc_naive(empresa.assinatura_inicio_em)
            fim_gratuidade_naive = m.Empresa._utc_naive(empresa.acesso_gratuito_ate)
            self.assertEqual(empresa.plano, "mensal")
            self.assertEqual(empresa.status_pagamento, "ativo")
            self.assertGreaterEqual(inicio_gravado, fim_gratuidade_naive)
            self.assertEqual(empresa.data_pagamento.date(), datetime.utcnow().date())
            fim_pago_esperado = inicio_gravado + timedelta(days=m.ASSINATURA_DIAS_MENSAL)
            self.assertEqual(m.Empresa._utc_naive(empresa.assinatura_expira_em), fim_pago_esperado)
            # Após o período gratuito, a assinatura paga continua vigente.
            empresa.acesso_gratuito_ate = agora - timedelta(seconds=1)
            m.db.session.commit()
            m.db.session.expire_all()
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            self.assertTrue(empresa.assinatura_ativa)
            inicio_antes = m.Empresa._utc_naive(empresa.assinatura_inicio_em)
            pagamento_em = empresa.data_pagamento
        with m.app.app_context():
            with patch.object(m, "_mp_get_payment", return_value=pagamento), patch.object(m, "_send_email") as email:
                duplicado = m._processar_pagamento("payment-contract-001")
        self.assertTrue(duplicado["duplicado"])
        email.assert_not_called()
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            self.assertEqual(m.Empresa._utc_naive(empresa.assinatura_inicio_em), inicio_antes)
            self.assertEqual(empresa.data_pagamento, pagamento_em)

    def test_pagamento_com_conta_recebedora_ou_comprador_divergente_nao_ativa(self):
        m = self.app_module
        contrato, _ = self._iniciar_checkout_mock("mensal")
        base = {
            "id": "payment-identity-test",
            "status": "approved",
            "external_reference": contrato.external_reference,
            "transaction_amount": 37.00,
            "currency_id": "BRL",
            "collector_id": 880001,
            "live_mode": False,
            "payer": {"id": 990001},
        }
        variacoes = [
            {**base, "collector_id": 123456},
            {**base, "live_mode": True},
            {**base, "payer": {"id": 123456}},
        ]
        for pagamento in variacoes:
            with m.app.app_context():
                with self.subTest(collector=pagamento.get("collector_id"),
                                  live_mode=pagamento.get("live_mode"),
                                  payer=pagamento.get("payer")):
                    with self.assertRaises(RuntimeError):
                        m._processar_pagamento_contrato(
                            "payment-identity-test", pagamento, m.db.session.get(
                                m.CheckoutContrato, contrato.id
                            )
                        )
                    m.db.session.rollback()

    def test_ambiente_producao_exige_credenciais_dedicadas_sem_fallback_hml(self):
        m = self.app_module
        with patch.dict(os.environ, {
            "ACHETECE_BILLING_ENV": "production",
            "ACHETECE_HML_EXPECTED_DB_NAME": "achetece_release_v1_test",
            "ACHETECE_MP_TEST_TOKEN_CONFIRMED": "1",
            "MP_ACCESS_TOKEN": "TOKEN_LEGADO",
            "MP_COLLECTOR_ID": "880001",
        }, clear=True):
            with self.assertRaises(RuntimeError):
                m._achetece_mp_access_token()
            with self.assertRaises(RuntimeError):
                m._achetece_mp_collector_id()

    def test_pagamento_com_valor_ou_moeda_divergente_nao_ativa_empresa(self):
        m = self.app_module
        with m.app.app_context():
            m.PLAN_YEARLY = 377.40
        contrato, _ = self._iniciar_checkout_mock("anual")
        pagamento = {
            "id": "payment-contract-invalid",
            "status": "approved",
            "external_reference": contrato.external_reference,
            "transaction_amount": 37.00,
            "currency_id": "BRL",
            "collector_id": 880001,
            "live_mode": False,
            "payer": {"id": 990001},
        }
        with m.app.app_context():
            with patch.object(m, "_mp_get_payment", return_value=pagamento):
                with self.assertRaises(RuntimeError):
                    m._processar_pagamento("payment-contract-invalid")
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, self.gratuidade_empresa_id)
            self.assertEqual(empresa.status_pagamento, "pendente")
            self.assertIsNone(empresa.data_pagamento)
            self.assertIsNone(empresa.assinatura_inicio_em)
            self.assertIsNone(m.CheckoutContrato.query.filter_by(
                id=contrato.id
            ).one().payment_id)

    def test_busca_e_exportacao_usam_o_universo_filtrado(self):
        self.assertEqual(self.client.get('/admin/empresas').status_code, 302)
        self.assertEqual(self.client.get('/admin/empresas/exportar').status_code, 302)
        self.autenticar()
        inicio = self.client.get('/admin/empresas')
        self.assertEqual(inicio.status_code, 200)
        self.assertNotIn('Z Malharia Remota', inicio.get_data(as_text=True))
        resultado = self.client.get('/admin/empresas?q=alvo')
        self.assertIn('Z Malharia Remota', resultado.get_data(as_text=True))
        self.assertNotIn('Empresa 01', resultado.get_data(as_text=True))
        pagina_invalida = self.client.get('/admin/empresas?pagina=inválida')
        self.assertEqual(pagina_invalida.status_code, 200)

        exportacao = self.client.get('/admin/empresas/exportar?estado=SC&plano=anual')
        self.assertEqual(exportacao.status_code, 200)
        self.assertEqual(exportacao.headers['Cache-Control'], 'no-store')
        linhas = list(csv.reader(io.StringIO(exportacao.data.decode('utf-8-sig'))))
        self.assertEqual(len(linhas), 2)
        self.assertEqual(linhas[1][0], "'=SUM(2+2)")
        self.assertEqual(linhas[1][1], 'Fábrica Especial')

    def test_arquivamento_exige_autorizacao_e_confirmacao_e_preserva_dados(self):
        ficha = f'/admin/empresas/{self.empresa_id}'
        rota = f'{ficha}/arquivar'
        self.assertEqual(self.client.post(rota).status_code, 302)
        self.autenticar()
        self.assertEqual(self.client.get(ficha).status_code, 200)
        with self.client.session_transaction() as sessao:
            token = sessao['admin_csrf']
        self.assertEqual(self.client.post(rota, data={'confirmar': 'sim'}).status_code, 400)
        self.assertEqual(self.client.post(rota, data={'csrf_token': token}).status_code, 400)
        legado = self.client.get(f'/admin/editar_status/{self.empresa_id}?status=pendente')
        self.assertEqual(legado.status_code, 410)

        for _ in range(2):
            response = self.client.post(rota, data={'csrf_token': token, 'confirmar': 'sim'})
            self.assertEqual(response.status_code, 302)
        m = self.app_module
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, self.empresa_id)
            self.assertTrue(empresa.assinatura_ativa)
            self.assertEqual(empresa.status_pagamento, 'ativo')
            self.assertEqual(len(empresa.teares), 1)
            registro = m.EmpresaArquivamento.query.one()
            self.assertEqual(registro.empresa_id, empresa.id)
            self.assertEqual(registro.administrador, self.app_module.ADMIN_EMAIL)
        self.assertIn('Empresa arquivada em', self.client.get(ficha).get_data(as_text=True))
        lista = self.client.get('/admin/empresas?visibilidade=arquivada').get_data(as_text=True)
        self.assertIn('Fábrica Especial', lista)
        self.assertNotIn('Empresa 01', lista)

    def _concluir_cadastro_com_campanha(self, campanha=True):
        m = self.app_module
        query = '?campanha=LANCAMENTO90' if campanha else ''
        self.assertEqual(self.client.get('/cadastro' + query).status_code, 200)
        response = self.client.post('/cadastro', data={
            'tipo_pessoa': 'pj', 'cpf_cnpj': '12345678000199',
            'nome': 'Responsável Teste', 'apelido': 'Malharia Campanha Teste',
            'email': 'campanha-teste@example.invalid', 'senha': 'senha-teste-123',
            'telefone': '47999990000',
        })
        self.assertEqual(response.status_code, 302)
        with m.app.app_context():
            empresa = m.Empresa.query.filter_by(email='campanha-teste@example.invalid').one()
            empresa_id = empresa.id
            self.assertIsNone(empresa.acesso_gratuito_ate)
        self.assertEqual(self.client.get('/editar_empresa').status_code, 200)
        with self.client.session_transaction() as sessao:
            csrf = sessao['empresa_edicao_csrf']
        resposta = self.client.post('/editar_empresa', data={
            'csrf_token': csrf, 'nome': 'Malharia Campanha Teste',
            'apelido': 'Malharia Campanha Teste',
            'email': 'campanha-teste@example.invalid',
            'cidade': 'Jaraguá do Sul', 'estado': 'SC',
            'telefone': '47999990000', 'rua': 'Rua de Teste',
            'numero': '100', 'complemento': '', 'bairro': 'Centro',
            'linkedin': '', 'cnpj': '', 'cep': '89251000',
        })
        self.assertEqual(resposta.status_code, 302)
        return empresa_id

    def test_campanha_concede_90_dias_somente_apos_cadastro_completo(self):
        m = self.app_module
        empresa_id = self._concluir_cadastro_com_campanha(campanha=True)
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, empresa_id)
            inicio = empresa._utc_naive(empresa.acesso_gratuito_concedido_em)
            fim = empresa._utc_naive(empresa.acesso_gratuito_ate)
            self.assertIsNotNone(inicio)
            self.assertEqual(fim - inicio, timedelta(days=90))
            self.assertEqual(empresa.acesso_gratuito_origem, 'LANCAMENTO90')
            self.assertEqual(empresa.acesso_gratuito_concedido_por, 'sistema:LANCAMENTO90')
            self.assertEqual(empresa.status_pagamento, 'pendente')
            self.assertIsNone(empresa.data_pagamento)
            self.assertTrue(empresa.gratuidade_lancamento_ativa)
            self.assertTrue(empresa.assinatura_ativa)
            self.assertEqual(m._situacao_assinatura(empresa)[0], 'gratuidade_ativa')
            m.db.session.add(m.Tear(
                marca='Mayer', modelo='Teste 90 dias', tipo='MONO', finura=28,
                diametro=30, alimentadores=90, elastano='Não', empresa_id=empresa_id,
            ))
            m.db.session.commit()
            self.assertEqual(
                m.Tear.query.join(m.Empresa).filter(
                    m.Tear.empresa_id == empresa_id, m.empresa_publicavel(),
                ).count(),
                1,
            )
            # O próprio vencimento retira a empresa das buscas sem scheduler ou cobrança.
            empresa.acesso_gratuito_ate = datetime.now(UTC) - timedelta(seconds=1)
            m.db.session.commit()
            m.db.session.expire_all()
            empresa = m.db.session.get(m.Empresa, empresa_id)
            self.assertFalse(empresa.gratuidade_lancamento_ativa)
            self.assertFalse(empresa.assinatura_ativa)
            self.assertEqual(
                m.Tear.query.join(m.Empresa).filter(
                    m.Tear.empresa_id == empresa_id, m.empresa_publicavel(),
                ).count(),
                0,
            )
            self.assertEqual(empresa.status_pagamento, 'pendente')
            self.assertIsNone(empresa.data_pagamento)
        with self.client.session_transaction() as sessao:
            self.assertNotIn(m.SESSION_CAMPANHA_GRATUIDADE, sessao)
            self.assertNotIn(m.SESSION_CAMPANHA_EMPRESA_PENDENTE, sessao)

    def test_link_da_campanha_funciona_no_formulario_completo_de_cadastro(self):
        m = self.app_module
        self.assertEqual(self.client.get('/cadastro?campanha=LANCAMENTO90').status_code, 200)
        response = self.client.post('/cadastrar_empresa', data={
            'nome': 'Malharia Formulário Completo',
            'apelido': 'Malharia Formulário Completo',
            'email': 'formulario-completo@example.invalid',
            'senha': 'senha-teste-123',
            'cidade': 'Jaraguá do Sul',
            'estado': 'SC',
            'telefone': '47999990000',
            'responsavel_nome': 'Responsável',
            'responsavel_sobrenome': 'Teste',
            'rua': 'Rua de Teste',
            'numero': '100',
            'complemento': '',
            'bairro': 'Centro',
            'cep': '89251000',
        })
        self.assertEqual(response.status_code, 302)
        with m.app.app_context():
            empresa = m.Empresa.query.filter_by(email='formulario-completo@example.invalid').one()
            inicio = empresa._utc_naive(empresa.acesso_gratuito_concedido_em)
            fim = empresa._utc_naive(empresa.acesso_gratuito_ate)
            self.assertEqual(fim - inicio, timedelta(days=90))
            self.assertEqual(empresa.acesso_gratuito_origem, 'LANCAMENTO90')
            self.assertEqual(empresa.status_pagamento, 'pendente')
            self.assertIsNone(empresa.data_pagamento)

    def test_cadastro_sem_campanha_nao_concede_gratuidade(self):
        m = self.app_module
        empresa_id = self._concluir_cadastro_com_campanha(campanha=False)
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, empresa_id)
            self.assertIsNone(empresa.acesso_gratuito_ate)
            self.assertIsNone(empresa.acesso_gratuito_concedido_em)
            self.assertIsNone(empresa.acesso_gratuito_origem)
            self.assertFalse(empresa.assinatura_ativa)

    def test_formulario_incompleto_nao_inicia_gratuidade(self):
        m = self.app_module
        self.client.get('/cadastro?campanha=LANCAMENTO90')
        self.client.post('/cadastro', data={
            'tipo_pessoa': 'pj', 'nome': 'Responsável Parcial',
            'apelido': 'Malharia Parcial', 'email': 'parcial@example.invalid',
            'senha': 'senha-teste-123', 'telefone': '47999990000',
        })
        self.client.get('/editar_empresa')
        with self.client.session_transaction() as sessao:
            csrf = sessao['empresa_edicao_csrf']
        response = self.client.post('/editar_empresa', data={
            'csrf_token': csrf, 'nome': 'Malharia Parcial',
            'apelido': 'Malharia Parcial', 'email': 'parcial@example.invalid',
            'cidade': 'Jaraguá do Sul', 'estado': 'SC',
            'telefone': '47999990000', 'rua': '', 'numero': '', 'cep': '',
        })
        self.assertEqual(response.status_code, 200)
        with m.app.app_context():
            empresa = m.Empresa.query.filter_by(email='parcial@example.invalid').one()
            self.assertIsNone(empresa.acesso_gratuito_ate)
            self.assertIsNone(empresa.acesso_gratuito_origem)

    def test_rotas_manuales_desativadas_e_historico_preservado(self):
        m = self.app_module
        empresa_id = self.gratuidade_empresa_id
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, empresa_id)
            empresa.acesso_gratuito_ate = datetime.now(UTC) + timedelta(days=30)
            empresa.acesso_gratuito_concedido_em = datetime.now(UTC)
            empresa.acesso_gratuito_concedido_por = 'admin-legado@example.invalid'
            m.db.session.commit()
        self.autenticar()
        ficha = f'/admin/empresas/{empresa_id}'
        self.assertEqual(self.client.get(ficha).status_code, 200)
        html = self.client.get(ficha).get_data(as_text=True)
        self.assertIn('admin-legado@example.invalid', html)
        self.assertNotIn('Atualizar gratuidade', html)
        self.assertEqual(self.client.post(f'{ficha}/gratuidade', data={'data_fim': '2027-06-16'}).status_code, 410)
        self.assertEqual(self.client.post(f'{ficha}/gratuidade/remover', data={'confirmar': 'sim'}).status_code, 410)
        with m.app.app_context():
            empresa = m.db.session.get(m.Empresa, empresa_id)
            self.assertIsNotNone(empresa.acesso_gratuito_ate)
            self.assertEqual(empresa.acesso_gratuito_concedido_por, 'admin-legado@example.invalid')
            self.assertEqual(empresa.status_pagamento, 'pendente')
            self.assertIsNone(empresa.data_pagamento)

    def test_desarquivamento_mantem_historico_e_rejeita_confirmacao_antiga(self):
        m = self.app_module
        ficha = f'/admin/empresas/{self.empresa_id}'
        rota = f'{ficha}/desarquivar'
        self.assertEqual(self.client.post(rota).status_code, 302)
        self.autenticar()
        self.client.get(ficha)
        with self.client.session_transaction() as sessao:
            token = sessao['admin_csrf']
        dados = {'csrf_token': token, 'confirmar': 'sim'}
        with m.app.app_context():
            original = m.db.session.get(m.Empresa, self.empresa_id).data_pagamento
        for ciclo in (1, 2):
            self.assertEqual(self.client.post(f'{ficha}/arquivar', data=dados).status_code, 302)
            with m.app.app_context():
                ativo = m.db.session.get(m.EmpresaArquivamento, self.empresa_id)
                data = ativo.registrado_em.isoformat()
            form = dict(dados, arquivado_em=data)
            self.assertEqual(self.client.post(rota, data={'confirmar': 'sim'}).status_code, 400)
            self.assertEqual(self.client.post(rota, data={'csrf_token': token}).status_code, 400)
            self.assertEqual(self.client.post(rota, data=dict(form, arquivado_em='antigo')).status_code, 409)
            for _ in range(2):
                self.assertEqual(self.client.post(rota, data=form).status_code, 302)
            with m.app.app_context():
                self.assertIsNone(m.db.session.get(m.EmpresaArquivamento, self.empresa_id))
                self.assertEqual(m.EmpresaDesarquivamento.query.count(), ciclo)
                evento = m.EmpresaDesarquivamento.query.order_by(
                    m.EmpresaDesarquivamento.id.desc()).first()
                self.assertEqual(evento.arquivada_em.isoformat(), data)
                self.assertEqual(evento.arquivada_por, m.ADMIN_EMAIL)
                self.assertEqual(evento.desarquivada_por, m.ADMIN_EMAIL)
                empresa = m.db.session.get(m.Empresa, self.empresa_id)
                self.assertEqual((empresa.status_pagamento, empresa.data_pagamento), ('ativo', original))
                self.assertEqual(len(empresa.teares), 1)
            self.assertIn('Desarquivada em', self.client.get(ficha).get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
