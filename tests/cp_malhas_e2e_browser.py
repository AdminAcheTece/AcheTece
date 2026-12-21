"""CP-MALHAS.06: Chromium real + servidor Flask + PostgreSQL descartável.
Executar exclusivamente no loopback usando o DSN protegido da suíte CP-MALHAS.05.
"""
import csv
import io
import json
import os
from pathlib import Path
import sys
from threading import Thread
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server, WSGIRequestHandler
from werkzeug.security import generate_password_hash

from test_cp_malhas_busca import BuscaMalhasTests, ADMIN_EMAIL, ADMIN_SENHA

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("CP_MALHAS_BROWSER_OUT", "/tmp/cp-malhas06-browser"))
SCREEN_SIZES = [(320, 720),(390, 844),(768, 1024),(1024, 768),(1440, 900)]
NOME = "Malha experimental CP06"
RENOME = "Malha experimental CP06 revisada"
SENHA = "senha-teste-ficticio-CP06"
CODIGO = "CP06-TEAR"
checks = []
errors = []
blocked = set()


class Quiet(WSGIRequestHandler):
    def log(self, *args, **kwargs):
        pass


def check(nome, valor=True):
    assert valor, nome
    checks.append(nome)
    print("PASS:", nome, flush=True)


def no_overflow(page, alvo, w, h):
    page.set_viewport_size({"width": w, "height": h})
    page.locator(alvo).wait_for(state="visible")
    # Espera layout e fontes locais estabilizarem antes de medir.
    page.evaluate("document.fonts.ready")
    dims = page.evaluate("""selector => {
        const el=document.querySelector(selector), r=el.getBoundingClientRect();
        return {width:innerWidth,doc:document.documentElement.scrollWidth,
                body:document.body.scrollWidth,left:Math.round(r.left),
                right:Math.round(r.right),height:Math.round(r.height)};
    }""", alvo)
    check(f"layout {alvo} {w}x{h}: {json.dumps(dims)}",
          dims["doc"] <= w+1 and dims["body"] <= w+1 and dims["left"] >= -1
          and dims["right"] <= w+1 and dims["height"] > 0)


def snap(page, alvo, label, w):
    if w in (390,1440):
        element = page.locator(alvo)
        element.scroll_into_view_if_needed()
        # Screenshots são dados fictícios; recortes do controle e viewport, não sessão.
        page.screenshot(path=str(OUT / f"{label}-{w}.jpg"), type="jpeg", quality=78)


def visual(page, alvo, label):
    for w,h in SCREEN_SIZES:
        no_overflow(page, alvo, w,h)
        snap(page, alvo,label,w)


def aviso_finura(page, label):
    aviso = page.locator("#finura-ajuda")
    expect(aviso).to_have_count(1)
    expect(aviso).to_contain_text("Se o tear possuir mais de uma opção de finura/galga, cadastre o mesmo equipamento separadamente para cada finura disponível.")
    expect(page.locator("#finura")).to_have_attribute("aria-describedby", "finura-ajuda")
    check(f"{label}: aviso imediatamente abaixo do campo Finura",
          page.locator("#finura").evaluate("(el)=>el.nextElementSibling.id") == "finura-ajuda")
    for w,h in SCREEN_SIZES:
        no_overflow(page,"#finura-ajuda",w,h)
        check(f"{label}: aviso legível e sem corte em {w}px", aviso.evaluate(
            "(el)=>el.scrollWidth <= el.clientWidth+1 && el.scrollHeight <= el.clientHeight+1 && getComputedStyle(el).backgroundColor === 'rgb(234, 243, 252)'"))
        snap(page,"#finura-ajuda",label,w)


def checkbox(page, nome):
    return page.get_by_role("checkbox", name=nome, exact=True)


def busca(page, base, tipo_id, galga=None):
    page.goto(base + "/#filtros", wait_until="domcontentloaded")
    page.locator("#tipo_malha").select_option(str(tipo_id))
    page.locator("#galga").fill("" if galga is None else str(galga))
    assert page.locator("#filtros").evaluate("(f)=>f.checkValidity()"), page.locator("#filtros :invalid").count()
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.locator("#filtros button[type=submit]").click()
    u = urlsplit(page.url)
    print("Busca GET:", u.path, "tipo:", parse_qs(u.query).get("tipo_malha"), "fragmento:",u.fragment, flush=True)
    assert parse_qs(u.query).get("tipo_malha") == [str(tipo_id)], page.url
    assert u.fragment == "resultados", page.url
    expect(page.locator("#resultados")).to_be_visible()
    return {x.strip() for x in page.locator(".ca05-code").all_text_contents()}


def run():
    # O fixture recusa qualquer banco fora do loopback, não vazio ou de nome diferente.
    BuscaMalhasTests.setUpClass()
    fixture = BuscaMalhasTests("test_02_sem_filtro_preserva_teares_legados_e_visibilidade")
    fixture.setUp()
    m, conn = fixture.m, fixture.conn
    OUT.mkdir(parents=True, exist_ok=True)
    # Só altera credenciais da empresa fictícia do fixture (login real por senha).
    email = fixture.scalar("SELECT email FROM public.empresa WHERE id=%s", (fixture.empresas["A"],))
    conn.execute("UPDATE public.empresa SET senha=%s WHERE id=%s",
                 (generate_password_hash(SENHA), fixture.empresas["A"]))
    # Bloqueia conexões Python não locais. O Chromium também terá rotas externas abortadas.
    def network_guard(event,args):
        if event in ("socket.connect","socket.sendto") and len(args)>1:
            address=args[1]
            if isinstance(address,tuple) and address[0] not in ("127.0.0.1","::1","localhost"):
                raise RuntimeError("I/O de rede externa proibido")
        if event=="socket.getaddrinfo" and args[0] not in ("127.0.0.1","::1","localhost",None):
            raise RuntimeError("DNS externo proibido")
    sys.addaudithook(network_guard)
    server = make_server("127.0.0.1",0,m.app,threaded=True,request_handler=Quiet)
    thread = Thread(target=server.serve_forever,daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"

    def secure_route(route):
        u=urlsplit(route.request.url)
        if u.scheme=="http" and u.hostname=="127.0.0.1" and u.port==server.server_port:
            route.continue_()
        else:
            blocked.add(u.hostname or u.scheme)
            route.abort()

    def current_links(tear_id):
        return {i for i, in conn.execute(
            "SELECT tipo_malha_id FROM public.teares_tipos_malhas WHERE tear_id=%s",(tear_id,)).fetchall()}

    def company_financial_snapshot():
        return conn.execute("""SELECT id,status_pagamento,plano,data_pagamento,assinatura_inicio_em,
            acesso_gratuito_ate,acesso_gratuito_concedido_em,acesso_gratuito_concedido_por,
            acesso_gratuito_origem FROM public.empresa ORDER BY id""").fetchall()

    financial = company_financial_snapshot()
    contracts = fixture.scalar("SELECT count(*) FROM public.checkout_contrato")
    try:
        with sync_playwright() as p:
            args=["--no-sandbox","--disable-dev-shm-usage","--disable-background-networking",
                  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost"]
            kwargs={"headless":True,"args":args}
            if os.getenv("CP_MALHAS_CHROMIUM_EXECUTABLE"):
                kwargs["executable_path"]=os.environ["CP_MALHAS_CHROMIUM_EXECUTABLE"]
            browser=p.chromium.launch(**kwargs)
            print("Chromium:",browser.version,flush=True)
            def page():
                context=browser.new_context(viewport={"width":1440,"height":900},
                    reduced_motion="reduce",accept_downloads=True,service_workers="block")
                context.route("**/*",secure_route)
                tab=context.new_page()
                tab.set_default_timeout(10000)
                tab.on("pageerror",lambda e:errors.append(str(e)))
                return tab

            admin, malharia, publico = page(), page(), page()
            check("01 acesso anônimo não abre catálogo administrativo",
                  publico.request.get(base+"/admin/tipos-malhas",max_redirects=0).status==302)
            admin.goto(base+"/admin/login")
            admin.locator("#email").fill(ADMIN_EMAIL)
            admin.locator("#senha").fill(ADMIN_SENHA)
            admin.locator("form.login button[type=submit]").click()
            admin.wait_for_url("**/admin/empresas")
            admin.get_by_role("link",name="Tipos de Malhas",exact=True).click()
            expect(admin.get_by_role("heading",name="Tipos de Malhas",exact=True)).to_be_visible()
            check("02 login real do administrador e menu Tipos de Malhas")
            admin.locator("#cadastro-malha input[name=nome]").fill(NOME)
            admin.get_by_role("button",name="Adicionar tipo de malha").click()
            row=admin.locator("tr[data-tipo-malha-id]").filter(has_text=NOME)
            expect(row).to_have_count(1)
            novo=int(row.get_attribute("data-tipo-malha-id"))
            check("03 cadastrar tipo pelo formulário real",fixture.scalar("SELECT nome FROM public.tipos_malhas WHERE id=%s",(novo,))==NOME)
            visual(admin,"#cadastro-malha","admin")
            # Login de malharia real com senha, sem OTP, sem e-mail, sem checkout.
            malharia.goto(base+"/login/senha?email="+email)
            malharia.locator("#senha").fill(SENHA)
            malharia.locator("form button[type=submit]").click()
            malharia.wait_for_url("**/painel_malharia**")
            malharia.locator("a.portal-novo").click()
            expect(malharia.get_by_role("heading",name="Cadastrar novo tear",exact=True)).to_be_visible()
            check("04 login real da malharia e novo tear")
            for key,value in {"codigo_interno":CODIGO,"marca":"Marca CP06 fictícia","modelo":"Circular CP06",
                              "finura":"28","diametro":"30","alimentadores":"90",
                              "pistas_cilindro":"4","pistas_disco":"0"}.items():
                malharia.locator("#"+key).fill(value)
            malharia.locator("#tipo").select_option("MONO")
            malharia.locator("#elastano").select_option("Sim")
            checkbox(malharia,NOME).check()
            checkbox(malharia,"Dry").check()
            aviso_finura(malharia,"aviso-cadastro")
            visual(malharia,".portal-malhas","cadastro")
            malharia.get_by_role("button",name="Salvar tear").click()
            malharia.wait_for_url("**/painel/teares")
            tear_id=fixture.scalar("SELECT id FROM public.tear WHERE empresa_id=%s AND codigo_interno=%s",
                                   (fixture.empresas["A"],CODIGO))
            codigo=f"T-{tear_id:06d}"
            check("05 cadastro grava os dois vínculos conjuntamente",current_links(tear_id)=={novo,fixture.dry})
            check("06 busca por produto encontra o tear",busca(publico,base,novo)=={codigo})
            check("07 combinação tipo de malha + galga incompatível não retorna tear",busca(publico,base,novo,99)==set())
            check("08 busca combinada retorna exatamente o tear",busca(publico,base,novo,28)=={codigo})
            expect(publico.locator(".filter-chips")).to_contain_text(NOME)
            visual(publico,"#filtros","busca")

            # CP-BUSCA-COMPACTA: controles na linha e painéis independentes abaixo.
            resultado = publico.locator(".ca05-tear").filter(has=publico.locator(".ca05-code").filter(has_text=codigo))
            detalhes = resultado.locator(".ca05-tear-malhas")
            botao_malhas = resultado.locator(".ca05-fabrics-button")
            mais = resultado.locator(".ca05-more-button")
            painel = detalhes.locator(".ca05-malhas-painel")
            painel_mais = resultado.locator(".ca05-tear-details dl")
            expect(botao_malhas).to_have_text("Ver malhas (2)", use_inner_text=True)
            expect(painel).not_to_be_visible()
            expect(resultado.locator(".ca05-code")).not_to_be_visible()
            expect(painel_mais).not_to_be_visible()
            url_antes = publico.url
            for w,h in SCREEN_SIZES:
                no_overflow(publico, ".ca05-tear-row", w,h)
                check(f"CP-BUSCA-COMPACTA: posição dos controles {w}px", resultado.evaluate("""el => {
                    const box = s => el.querySelector(s).getBoundingClientRect();
                    const name = box('.ca05-company-name'), profile = box('.ca05-profile'),
                          more = box('.ca05-more-button'), elastano = box('.ca05-spec:nth-of-type(5)'),
                          fabrics = box('.ca05-fabrics-button');
                    const wa = el.querySelector('.ca05-whatsapp');
                    const aligned = (a,b) => Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top);
                    return profile.left>=name.right-1 && aligned(name,profile)
                        && (!wa || (box('.ca05-whatsapp').left>=profile.right-1 && aligned(profile,box('.ca05-whatsapp'))))
                        && more.left>=elastano.right-1 && aligned(more,elastano)
                        && (innerWidth<=960 ? fabrics.top>=more.bottom-1 : aligned(fabrics,more));
                }"""))
                snap(publico, ".ca05-tear-row", "compacta", w)
            botao_malhas.click()
            expect(painel).to_be_visible()
            expect(botao_malhas).to_have_attribute("aria-expanded","true")
            expect(botao_malhas).to_have_text("Ocultar malhas", use_inner_text=True)
            expect(painel.locator("li")).to_have_text(["Dry", NOME])
            visual(publico, ".ca05-malhas-painel", "ver-malhas")
            mais.click()
            expect(painel_mais).to_be_visible()
            expect(painel_mais).to_contain_text(codigo)
            expect(painel_mais).to_contain_text("90")
            expect(mais).to_have_attribute("aria-expanded","true")
            expect(painel).to_be_visible()
            visual(publico, ".ca05-tear-details dl", "compacta-mais")
            check("CP-BUSCA-COMPACTA: painéis independentes, sem navegação ou identificação",
                  publico.url == url_antes and not publico.locator("#cadastro-visitante").evaluate("(el)=>el.open"))
            mais.click()
            expect(painel_mais).not_to_be_visible()
            expect(painel).to_be_visible()
            botao_malhas.click()
            expect(painel).not_to_be_visible()
            check("CP-BUSCA-COMPACTA: recolhimento independente")
            perfil = resultado.locator(".ca05-profile")
            expect(perfil).to_have_text("Ver")
            expect(perfil).to_have_attribute("href", resultado.locator(".ca05-company-name").get_attribute("href"))
            perfil.click()
            expect(publico.locator("#cadastro-visitante")).to_be_visible()
            publico.locator("#cadastro-visitante [data-fechar]").click()
            check("CP-BUSCA-COMPACTA: identificação de visitante preservada")

            # CSV e JSON reais, sem dados de produção.
            csv_response=publico.request.get(base+f"/exportar?tipo_malha={novo}&galga=28")
            csv_rows=list(csv.DictReader(io.StringIO(csv_response.text())))
            check("09 CSV mantém somente o tear compatível",csv_response.ok and len(csv_rows)==1 and csv_rows[0]["Modelo"]=="Circular CP06")
            data=publico.request.get(base+f"/utils/empresas_json?escopo=pagantes&tipo_malha={novo}").json()
            check("10 JSON mantém somente empresa elegível e contagem correta",len(data)==1 and data[0]["id"]==fixture.empresas["A"] and data[0]["teares"]==1)
            # Edição pelo formulário, inclusive seleção já marcada.
            malharia.goto(base+f"/editar_tear/{tear_id}")
            expect(checkbox(malharia,NOME)).to_be_checked()
            expect(checkbox(malharia,"Dry")).to_be_checked()
            checkbox(malharia,"Dry").uncheck()
            checkbox(malharia,"Ribana").check()
            aviso_finura(malharia,"aviso-edicao")
            visual(malharia,".portal-malhas","edicao")
            malharia.locator(".portal-formulario button[type=submit]").click()
            malharia.wait_for_url("**/painel_malharia**")
            check("11 edição substitui somente vínculos escolhidos",current_links(tear_id)=={novo,fixture.ribana})
            # Admin no celular: renomeia, desativa, reativa; mantém o ID e histórico.
            admin.set_viewport_size({"width":390,"height":844})
            admin.goto(base+"/admin/tipos-malhas")
            row=admin.locator(f'tr[data-tipo-malha-id="{novo}"]')
            row.get_by_role("link",name=f"Editar {NOME}").click()
            admin.locator("#cadastro-malha input[name=nome]").fill(RENOME)
            admin.get_by_role("button",name="Salvar alterações").click()
            expect(admin.locator(f'tr[data-tipo-malha-id="{novo}"]')).to_contain_text(RENOME)
            check("12 renomeação mantém ID e vínculo",current_links(tear_id)=={novo,fixture.ribana})
            check("13 filtro atualizado com novo nome",busca(publico,base,novo)=={codigo})
            admin.locator(f'tr[data-tipo-malha-id="{novo}"]').get_by_role("button",name=f"Desativar {RENOME}").click()
            expect(admin.locator(f'tr[data-tipo-malha-id="{novo}"]')).to_contain_text("Inativo")
            publico.goto(base+f"/?tipo_malha={novo}#resultados")
            check("14 tipo inativo não retorna e não aparece como opção ativa",not publico.locator(".ca05-code").count() and publico.locator("#tipo_malha option").filter(has_text=RENOME).count()==0)
            malharia.set_viewport_size({"width":390,"height":844})
            malharia.goto(base+f"/editar_tear/{tear_id}")
            desativado=malharia.locator(f'input[name="tipos_malhas"][value="{novo}"]')
            expect(desativado).to_be_checked()
            expect(desativado).to_be_disabled()
            expect(checkbox(malharia,"Ribana")).to_be_checked()
            check("15 tipo desativado preservado mas não selecionável em novo cadastro")
            malharia.locator(".portal-formulario button[type=submit]").click()
            malharia.wait_for_url("**/painel_malharia**")
            check("16 salvar no celular não apaga vínculo histórico",current_links(tear_id)=={novo,fixture.ribana})
            admin.locator(f'tr[data-tipo-malha-id="{novo}"]').get_by_role("button",name=f"Ativar {RENOME}",exact=True).click()
            expect(admin.locator(f'tr[data-tipo-malha-id="{novo}"]')).to_contain_text("Ativo")
            publico.set_viewport_size({"width":390,"height":844})
            check("17 reativação volta a habilitar resultado no celular",busca(publico,base,novo)=={codigo})
            check("18 segurança da propriedade da malharia",malharia.request.get(base+f"/editar_tear/{fixture.teares['B1']}",max_redirects=0).status==403)
            check("19 mutação sem CSRF rejeitada",malharia.request.post(base+f"/editar_tear/{tear_id}",form={"tipos_malhas_form":"1","tipos_malhas":novo}).status==400)
            check("20 nenhum dado financeiro ou contrato fictício alterado",company_financial_snapshot()==financial and fixture.scalar("SELECT count(*) FROM public.checkout_contrato")==contracts)
            check("21 nenhum erro JavaScript não tratado",not errors)
            check("22 ativos e telas antigas seguem disponíveis",
                  publico.request.get(base+"/malharia_info").status==200 and publico.request.get(base+"/guia").status==200)
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()
        fixture.doCleanups()
        BuscaMalhasTests.doClassCleanups()
        (OUT/"evidence.json").write_text(json.dumps({"checks":checks,"count":len(checks),
                  "page_errors":errors,"external_origins_blocked":sorted(blocked)},ensure_ascii=False,indent=2))
    print(f"CP-MALHAS.06: {len(checks)} verificações E2E/visuais aprovadas",flush=True)


if __name__ == "__main__":
    run()

