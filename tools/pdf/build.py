"""Gera os PDFs entregáveis do case a partir dos .md de case-pratico/.

Requisitos: pandoc, mermaid-cli (mmdc) e Google Chrome (ou Chromium; caminho em CHROME_PATH).
Uso: python3 tools/pdf/build.py
"""
import hashlib
import html
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / "case-pratico"
DIAG = ROOT / "diagrams"
OUT = ROOT / "entregaveis"
DOCS_OUT = OUT / "documentos"
BUILD = HERE / ".build"
CHROME = os.environ.get("CHROME_PATH", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

TITLE = "Plataforma Acadêmica SME"
SUBTITLE = "Proposta de arquitetura e plano de modernização do sistema legado"
AUTHOR = "Bruno Aquino · Arquiteto de Soluções"
DATE = "Dezembro de 2026"
FOOTER = "Plataforma Acadêmica SME — Proposta de Arquitetura"
CADERNO_FILE = "SME-Caderno-de-Diagramas.pdf"
COMPLETO_FILE = "SME-Proposta-de-Arquitetura-Completa.pdf"

DOCS = [
    ("00", "00-sumario-executivo.md", "Sumário executivo", "00-Sumario-Executivo"),
    ("01", "01-entendimento-e-diagnostico.md", "Entendimento e diagnóstico", "01-Entendimento-e-Diagnostico"),
    ("02", "02-requisitos-e-restricoes.md", "Requisitos e restrições", "02-Requisitos-e-Restricoes"),
    ("03", "03-proposta-de-solucao.md", "Proposta de solução", "03-Proposta-de-Solucao"),
    ("04", "04-arquitetura-aplicacao.md", "Arquitetura de aplicação", "04-Arquitetura-de-Aplicacao"),
    ("05", "05-arquitetura-infraestrutura.md", "Arquitetura de infraestrutura", "05-Arquitetura-de-Infraestrutura"),
    ("06", "06-integracao-legado-hybrid.md", "Integração com o legado e híbrido", "06-Integracao-Legado-e-Hibrido"),
    ("07", "07-avaliacao-microfrontend.md", "Avaliação de microfrontend", "07-Avaliacao-de-Microfrontend"),
    ("08", "08-plano-migracao-strangler.md", "Plano de migração", "08-Plano-de-Migracao"),
    ("09", "09-trade-offs-e-adrs.md", "Trade-offs e registros de decisão (ADRs)", "09-Trade-offs-e-ADRs"),
    ("10", "10-nao-funcionais-performance-ha-seguranca.md", "Desempenho, disponibilidade e segurança", "10-Nao-Funcionais"),
    ("11", "11-ganhos-e-estimativa-custos.md", "Ganhos e estimativa de custos", "11-Ganhos-e-Custos"),
    ("12", "12-observabilidade-migracao.md", "Observabilidade da migração", "12-Observabilidade-da-Migracao"),
]
DOC_BY_FILE = {d[1]: d for d in DOCS}

DIAGRAMS = {
    1: ("C4 — Contexto", "01-c4-contexto.png"),
    2: ("C4 — Containers", "02-c4-containers.png"),
    3: ("C4 — Componentes do Diário (React + Django)", "03-c4-componentes-diario.png"),
    4: ("Mapa de contextos (DDD)", "04-mapa-de-contextos-ddd.png"),
    5: ("Infraestrutura AWS (borda + on-premise existente)", "05-infraestrutura-aws.png"),
    6: ("Integração híbrida", "06-integracao-hibrida.png"),
    7: ("Plano de migração (~12 meses)", "07-plano-de-migracao.png"),
    8: ("Observabilidade da migração", "08-observabilidade-da-migracao.png"),
    9: ("Fluxo — Autenticação na borda AWS", "09-fluxo-autenticacao-borda.png"),
    10: ("Fluxo — Lançamento de notas no pico", "10-fluxo-lancamento-de-notas.png"),
    11: ("Fluxo — Sincronização com o legado", "11-fluxo-sincronizacao-legado.png"),
    12: ("Fluxo — Emissão de documento oficial", "12-fluxo-emissao-documento.png"),
}

DESC = {
    1: "Pessoas, sistema Django + React, borda AWS, banco transacional on-premises, objetos no S3 e tensões com as restrições R1/R2.",
    2: "Borda AWS com ElastiCache for Redis; Amazon S3 sa-east-1 para documentos, backups e arquivos da SPA; oito microsserviços Django com banco próprio, RabbitMQ, Keycloak, OTel Collector, legado e workers Celery por serviço.",
    3: "Módulo diario da SPA React (oidc-client-ts, React Router, Dexie, TanStack Query) chamando Frequência e Notas; API e worker em implantações separadas, fila RabbitMQ própria e idempotência no Redis.",
    4: "Nove bounded contexts (identidade no Keycloak e oito microsserviços), relações upstream/downstream, eventos e ACL com o legado.",
    5: "Borda Multi-AZ com ElastiCache for Redis; S3 sa-east-1 com buckets privados, Object Lock, SSE-KMS e endpoint VPC; Direct Connect + VPN; datacenter existente.",
    6: "Direct Connect e VPN de contingência, JWKS do Keycloak para o Authorizer, ElastiCache for Redis, acesso privado ao S3, Vault para aplicação e PKI e Secrets Manager para a borda.",
    7: "Fases e critérios de avanço ao longo de ~12 meses, da estabilização do legado à visão-alvo, com pareceres de DPO e jurídico como pré-requisitos.",
    8: "Fontes (borda, navegador, Django, legado .NET, banco, filas/CDC, reconciliação) → OTel Collector e CloudWatch/X-Ray → Prometheus, Loki, Tempo → Grafana; go/no-go e gatilhos de rollback.",
    9: "PKCE com Keycloak, decisão em cache no API Gateway, Lambda Authorizer com ElastiCache for Redis, 401/403 na borda e asserção verificada no serviço.",
    10: "Borda autentica; svc-notas usa Redis para idempotência, transação curta, outbox e nova tentativa.",
    11: "CDC com Debezium, camada anticorrupção, prevenção de loop, adapter reverso e reconciliação diária.",
    12: "202 Accepted em svc-documentos, fila prioritária e assinatura PAdES; S3 com Object Lock; svc-validacao serve a consulta pública com cache no CloudFront.",
}

DIAG_INDIVIDUAL = {
    "01": [1], "03": [1, 2], "04": [2, 4, 3, 10, 12], "05": [5], "06": [6, 9, 11],
    "08": [7, 11], "10": [8, 9, 10], "11": [5], "12": [8],
}
DIAG_COMPLETO = {
    "01": [1], "03": [2], "04": [4, 3, 10, 12], "05": [5], "06": [6, 9, 11],
    "08": [7], "12": [8],
}


def file_uri(p: Path) -> str:
    return "file://" + quote(str(p))


def render_mermaid(code: str) -> Path | None:
    h = hashlib.sha1(code.encode()).hexdigest()[:12]
    out = BUILD / "mermaid" / f"{h}.png"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    src = out.with_suffix(".mmd")
    src.write_text(code)
    cfg = BUILD / "mermaid" / "config.json"
    cfg.write_text('{"theme":"neutral","themeVariables":{"fontFamily":"Helvetica, Arial, sans-serif","fontSize":"15px"}}')
    r = subprocess.run(
        ["mmdc", "-i", str(src), "-o", str(out), "-s", "3", "-b", "white", "-c", str(cfg), "-w", "1400"],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not out.exists():
        print("mermaid falhou:", r.stderr[:300])
        return None
    return out


def replace_mermaid(md: str) -> str:
    def sub(m):
        img = render_mermaid(m.group(1))
        if not img:
            return m.group(0)
        return f'\n<div class="mermaid-fig"><img src="{file_uri(img)}"/></div>\n'
    return re.sub(r"```mermaid\n(.*?)```", sub, md, flags=re.S)


def rewrite_links(md: str, mode: str) -> str:
    def target_for(path: str, frag: str):
        name = path.split("/")[-1]
        if name == "README.md":
            return ("#caderno" if mode == "completo" else f"../{CADERNO_FILE}"), "Caderno de Diagramas"
        if name in DOC_BY_FILE:
            num, _, title, slug = DOC_BY_FILE[name]
            label = "Sumário executivo" if num == "00" else f"Documento {num} — {title}"
            if mode == "completo":
                anchor = f"#doc{num}-{frag}" if frag else f"#doc{num}"
                return anchor, label
            return f"{slug}.pdf", label
        return None, None

    def sub(m):
        text, url = m.group(1), m.group(2)
        if url.startswith(("http://", "https://", "#", "mailto:")):
            return m.group(0)
        path, _, frag = url.partition("#")
        new_url, label = target_for(path, frag)
        if not new_url:
            return text
        if re.fullmatch(r"`?[\w./-]+\.md`?", text.strip()) or text.strip() in (path, f"`{path}`"):
            text = label
        return f"[{text}]({new_url})"

    return re.sub(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)\)", sub, md)


def prepare_md(num: str, fname: str, mode: str) -> str:
    md = (ROOT / fname).read_text()
    md = replace_mermaid(md)
    md = rewrite_links(md, mode)
    return md


def pandoc(md: str, id_prefix: str) -> str:
    r = subprocess.run(
        ["pandoc", "-f", "gfm", "-t", "html5", f"--id-prefix={id_prefix}"],
        input=md, capture_output=True, text=True, check=True,
    )
    return r.stdout


def figure_html(n: int) -> str:
    title, fname = DIAGRAMS[n]
    return f"""
<section class="figure-page">
  <div class="fig-head">
    <span class="fig-num">Figura {n:02d}</span>
    <h3 class="fig-title">{html.escape(title)}</h3>
    <p class="fig-desc">{html.escape(DESC.get(n, ""))}</p>
  </div>
  <div class="fig-body"><img src="{file_uri(DIAG / fname)}"/></div>
</section>"""


def chapter_html(num: str, mode: str, diagrams: list[int]) -> str:
    _, fname, title, _ = DOC_BY_FILE[[d[1] for d in DOCS if d[0] == num][0]]
    body = pandoc(prepare_md(num, fname, mode), f"doc{num}-")
    label = "Sumário executivo" if num == "00" else f"Documento {num}"
    figs = ""
    if diagrams:
        figs = "".join(figure_html(n) for n in diagrams)
    return f"""
<section class="chapter" id="doc{num}">
  <div class="chapter-band"><span>{label}</span><span>{html.escape(TITLE)}</span></div>
  <div class="content">{body}</div>
</section>
{figs}"""


def cover_html(kicker: str, title: str, extra: str = "") -> str:
    return f"""
<section class="cover">
  <div class="cover-top">
    <div class="cover-kicker">{html.escape(kicker)}</div>
    <h1 class="cover-title">{html.escape(title)}</h1>
    <div class="cover-sub">{html.escape(SUBTITLE)}</div>
    {extra}
  </div>
  <div class="cover-bottom">
    <div class="cover-meta"><strong>Preparado por</strong><br/>{html.escape(AUTHOR)}</div>
    <div class="cover-meta"><strong>Data</strong><br/>{DATE}</div>
    <div class="cover-meta"><strong>Versão</strong><br/>1.0</div>
  </div>
</section>"""


def toc_html(items: list[tuple[str, str, str]]) -> str:
    rows = "".join(
        f'<li><a href="{href}"><span class="toc-num">{num}</span><span class="toc-title">{html.escape(t)}</span></a></li>'
        for num, t, href in items
    )
    return f'<section class="toc"><h2>Sumário</h2><ol>{rows}</ol></section>'


CSS = (HERE / "style.css").read_text()


def write_pdf(html_body: str, out_pdf: Path, name: str):
    doc = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"/>
<title>{html.escape(TITLE)}</title><style>{CSS.replace('__FOOTER__', FOOTER)}</style></head>
<body>{html_body}</body></html>"""
    h = BUILD / f"{name}.html"
    h.write_text(doc)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         "--allow-file-access-from-files", "--run-all-compositor-stages-before-draw",
         "--virtual-time-budget=20000", f"--print-to-pdf={out_pdf}", file_uri(h)],
        check=True, capture_output=True,
    )
    print("ok", out_pdf.relative_to(OUT))


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        shutil.rmtree(OUT)

    items = [(d[0] if d[0] != "00" else "—", d[2], f"#doc{d[0]}") for d in DOCS]
    items.append(("—", "Caderno de diagramas", "#caderno"))
    body = cover_html("Proposta técnica · Documento completo", TITLE)
    body += toc_html(items)
    for num, *_ in DOCS:
        body += chapter_html(num, "completo", DIAG_COMPLETO.get(num, []))
    body += '<section class="chapter" id="caderno"><div class="chapter-band"><span>Anexo</span><span>Caderno de diagramas</span></div><div class="content"><h1>Caderno de diagramas</h1><p>Todos os diagramas da proposta, em ordem. As figuras já apresentadas ao longo dos documentos são repetidas aqui para consulta rápida.</p></div></section>'
    body += "".join(figure_html(n) for n in DIAGRAMS)
    write_pdf(body, OUT / COMPLETO_FILE, "completo")

    cad = cover_html("Anexo · Caderno de diagramas", "Caderno de Diagramas")
    cad += toc_html([(f"{n:02d}", t, f"#fig{n}") for n, (t, _) in DIAGRAMS.items()])
    cad += "".join(figure_html(n).replace('<section class="figure-page">', f'<section class="figure-page" id="fig{n}">', 1) for n in DIAGRAMS)
    write_pdf(cad, OUT / CADERNO_FILE, "caderno")

    for num, _, title, slug in DOCS:
        b = cover_html("Sumário executivo" if num == "00" else f"Documento {num}", title)
        b += chapter_html(num, "individual", DIAG_INDIVIDUAL.get(num, []))
        write_pdf(b, DOCS_OUT / f"{slug}.pdf", slug)


if __name__ == "__main__":
    main()
