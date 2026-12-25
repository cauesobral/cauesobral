"""Gera os SVGs do README do perfil.

Uso:
    python tema/gerar.py                 # tema padrão (p3, azul)
    python tema/gerar.py --tema p5       # paleta vermelha
    python tema/gerar.py --stats         # só as estatísticas, via API do GitHub

Todo texto vira curva, porque o GitHub não carrega fontes externas em SVG.
"""

import argparse
import json
import math
import os
import random
import urllib.request
from datetime import date
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

RAIZ = Path(__file__).resolve().parent
SAIDA = RAIZ.parent / "assets"
USUARIO = "cauesobral"

# cor: destaque; fundo: preto do tema; papel: claro; brilho: detalhe raro
TEMAS = {
    "p5": {"cor": "#E3000F", "sombra": "#8E0009", "fundo": "#000000", "papel": "#FFFFFF", "brilho": "#FFE600", "frase": "Take your time", "lua": False},
    "p3": {"cor": "#1269E0", "sombra": "#0A2F7A", "fundo": "#030B22", "papel": "#FFFFFF", "brilho": "#7DF0FF", "frase": "Go Beyond!", "lua": True},
}
T = dict(TEMAS["p3"])

ANTON, BOWLBY = "Anton", "BowlbyOne"
CORPO, ITALICO = "BarlowCondensed-Bold", "BarlowCondensed-BlackItalic"


# ---------- texto em curvas ----------

@lru_cache
def fonte(nome):
    f = TTFont(RAIZ / "fontes" / f"{nome}.ttf")
    return f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm


def largura(s, nome, corpo):
    glifos, cmap, upm = fonte(nome)
    return sum(glifos[cmap[ord(c)]].width for c in s) * corpo / upm


def texto(s, x, y, corpo, cor, nome=CORPO, ancora="inicio", max_larg=None):
    if max_larg:
        corpo = min(corpo, corpo * max_larg / largura(s, nome, corpo))
    if ancora == "meio":
        x -= largura(s, nome, corpo) / 2
    elif ancora == "fim":
        x -= largura(s, nome, corpo)
    glifos, cmap, upm = fonte(nome)
    k = corpo / upm
    pen = SVGPathPen(glifos, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
    for c in s:
        g = glifos[cmap[ord(c)]]
        g.draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
        x += g.width * k
    return f'<path fill="{cor}" d="{pen.getCommands()}"/>'


def poli(pontos, cor, extra=""):
    p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pontos)
    return f'<polygon points="{p}" fill="{cor}" {extra}/>'


def recorte(s, x, base, corpo, rng, classe="", atraso=0.0):
    """Letras recortadas, cada uma no seu pedaço de papel. Devolve (svg, x final)."""
    estilos = [
        (T["papel"], T["fundo"], ANTON), (T["fundo"], T["papel"], BOWLBY),
        (T["cor"], T["papel"], ANTON), (T["papel"], T["cor"], BOWLBY),
        (T["fundo"], T["papel"], ITALICO), (T["papel"], T["fundo"], ITALICO),
    ]
    ant, out = None, []
    for i, c in enumerate(s):
        if c == " ":
            x += corpo * 0.3
            continue
        papel, tinta, nome = rng.choice([e for e in estilos if ant is None or e[0] != ant])
        ant = papel
        tam = corpo * rng.uniform(0.92, 1.08) * (0.8 if nome == BOWLBY else 1)
        lc = largura(c, nome, tam)
        w, h = lc + corpo * 0.2, corpo * 1.12
        topo = base - corpo * 0.99
        if c in "ÊÁÉÍÓÚÃÕÇ":
            topo -= corpo * 0.2
            h += corpo * 0.2
        j = lambda: rng.uniform(-0.05, 0.05) * corpo
        cantos = [(x + j(), topo + j()), (x + w + j(), topo + j()),
                  (x + w + j(), topo + h + j()), (x + j(), topo + h + j())]
        giro = rng.uniform(-6, 6)
        cx, cy = x + w / 2, topo + h / 2
        sombra = [(a + corpo * 0.05, b + corpo * 0.06) for a, b in cantos]
        out.append(
            f'<g transform="rotate({giro:.1f} {cx:.1f} {cy:.1f})">'
            f'<g class="{classe}" style="animation-delay:{atraso + i * 0.05:.2f}s">'
            + poli(sombra, T["sombra"] if papel != T["cor"] else T["fundo"])
            + poli(cantos, papel, f'stroke="{T["fundo"] if papel != T["fundo"] else T["papel"]}" stroke-width="2.5"')
            + texto(c, x + (w - lc) / 2, base, tam, tinta, nome) + "</g></g>")
        x += w + corpo * 0.015
    return "".join(out), x


# ---------- formas ----------

def estrela(cx, cy, r, cor, giro=0, dentro=0.45, extra=""):
    pts = []
    for i in range(10):
        a = math.radians(giro - 90 + i * 36)
        k = r if i % 2 == 0 else r * dentro
        pts.append((cx + k * math.cos(a), cy + k * math.sin(a)))
    return poli(pts, cor, extra)


def reticula(x0, y0, cols, lins, passo, cor, sentido=1):
    """Retícula de impressão que some ao longo do eixo x."""
    d = []
    for i in range(cols):
        f = 1 - i / cols if sentido > 0 else (i + 1) / cols
        r = passo * 0.46 * f
        for j in range(lins):
            x = x0 + i * passo + (passo / 2 if j % 2 else 0)
            y = y0 + j * passo * 0.87
            d.append(f"M{x - r:.1f} {y:.1f}a{r:.1f} {r:.1f} 0 1 0 {2 * r:.1f} 0a{r:.1f} {r:.1f} 0 1 0 {-2 * r:.1f} 0")
    return f'<path fill="{cor}" d="{"".join(d)}"/>'


def raios(cx, cy, r, n, cor):
    d = []
    for i in range(n):
        a, b = 2 * math.pi * i / n, 2 * math.pi * (i + 0.5) / n
        d.append(f"M{cx} {cy}L{cx + r * math.cos(a):.1f} {cy + r * math.sin(a):.1f}"
                 f"L{cx + r * math.cos(b):.1f} {cy + r * math.sin(b):.1f}Z")
    return f'<path fill="{cor}" d="{"".join(d)}"/>'


def icone(nome, x, y, lado, cor):
    svg = (RAIZ / "icones" / f"{nome}.svg").read_text()
    d = svg.split(' d="')[1].split('"')[0]
    return f'<path transform="translate({x:.1f} {y:.1f}) scale({lado / 24:.3f})" fill="{cor}" d="{d}"/>'


def salvar(nome, w, h, corpo, titulo, estilo=""):
    if estilo:
        estilo = f"<style>{estilo}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>"
    SAIDA.mkdir(exist_ok=True)
    (SAIDA / f"{nome}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">'
        f"<title>{escape(titulo)}</title>{estilo}{corpo}</svg>\n")


# ---------- peças ----------

def carta(desenho, rotulo, fundo, dx=0):
    """Carta 180x290 centrada na origem."""
    x, y = -90, -145
    return (f'<rect x="{x + 7}" y="{y + 9}" width="180" height="290" rx="8" fill="{T["sombra"]}"/>'
            f'<rect x="{x}" y="{y}" width="180" height="290" rx="8" fill="{T["papel"]}"/>'
            f'<rect x="{x + 9}" y="{y + 9}" width="162" height="272" rx="3" fill="{fundo}"/>'
            + desenho
            + poli([(-81, 88), (81, 78), (81, 136), (-81, 136)], T["papel"])
            + texto(rotulo, dx, 124, 34, T["fundo"], ANTON, "meio"))


def desenho_gato():
    f, b, p = T["fundo"], T["brilho"], T["papel"]
    return (raios(0, -30, 76, 14, T["cor"])
            + poli([(-58, -92), (-22, -62), (22, -62), (58, -92), (62, -18), (38, 26), (0, 42), (-38, 26), (-62, -18)], f,
                   f'stroke="{p}" stroke-width="4" stroke-linejoin="round"')
            + poli([(-47, -74), (-31, -58), (-49, -46)], T["cor"]) + poli([(47, -74), (31, -58), (49, -46)], T["cor"])
            + poli([(-46, -30), (-12, -14), (-22, 4), (-42, -4)], b) + poli([(46, -30), (12, -14), (22, 4), (42, -4)], b)
            + poli([(-29, -20), (-24, -17), (-27, 0), (-31, -2)], f) + poli([(29, -20), (24, -17), (27, 0), (31, -2)], f)
            + poli([(-7, 14), (7, 14), (0, 22)], p))


def desenho_mascara():
    f, p, c = T["fundo"], T["papel"], T["cor"]
    chama = "M34 -34C70 -48 60 -86 44 -112C44 -92 30 -92 28 -112C14 -92 22 -72 10 -58C6 -44 18 -34 34 -34Z"
    lua = "M52 -52A34 34 0 1 1 30 -112A27 27 0 0 0 52 -52Z"
    alto = f'<path fill="{T["brilho"]}" d="{lua}"/>' if T["lua"] else f'<path fill="{c}" d="{chama}"/>'
    return (alto
            + f'<path fill="{p}" stroke="{f}" stroke-width="3" d="M-74 -46L-40 -34L0 -26L40 -34L74 -46L70 2L46 32L16 26L0 6L-16 26L-46 32L-70 2Z"/>'
            + poli([(-58, -20), (-16, -6), (-24, 12), (-46, 12)], f) + poli([(58, -20), (16, -6), (24, 12), (46, 12)], f)
            + poli([(-4, 38), (4, 38), (0, 66)], c)
            + estrela(-54, -98, 15, c, 12) + estrela(-30, 54, 9, p, -10))


def desenho_trofeu():
    f, p = T["fundo"], T["papel"]
    return (raios(0, -36, 78, 16, T["sombra"])
            + f'<path fill="none" stroke="{f}" stroke-width="11" d="M-34 -78H-60C-60 -44 -46 -34 -28 -30M34 -78H60C60 -44 46 -34 28 -30"/>'
            + poli([(-42, -94), (42, -94), (32, -30), (10, -10), (10, 18), (32, 26), (34, 46), (-34, 46), (-32, 26), (-10, 18), (-10, -10), (-32, -30)], f)
            + estrela(0, -58, 24, p, 8))


def banner():
    rng = random.Random(11)
    w, h = 1000, 420
    contorno = [(0, 26), (420, 6), (1000, 30), (988, 404), (560, 416), (14, 396)]
    pts = " ".join(f"{a},{b}" for a, b in contorno)
    nome1, _ = recorte("CAUÊ", 500, 188, 134, rng, "l", 0.1)
    nome2, _ = recorte("SOBRAL", 478, 306, 98, rng, "l", 0.35)
    corpo = (
        f'<clipPath id="c"><polygon points="{pts}"/></clipPath><g clip-path="url(#c)">'
        + poli([(0, 0), (w, 0), (w, h), (0, h)], T["cor"])
        + f'<g class="r">{raios(215, 215, 1000, 22, T["sombra"])}</g>'
        + poli([(450, 0), (1000, 0), (1000, 420), (390, 420), (478, 240), (424, 214)], T["fundo"])
        + reticula(690, 14, 24, 13, 14, T["cor"], -1)
        + estrela(944, 330, 74, T["cor"], 14) + estrela(944, 330, 48, T["fundo"], 14) + estrela(944, 330, 26, T["cor"], 14)
        + "</g>"
        + f'<g transform="translate(98 222) rotate(-11) scale(.9)">{carta(desenho_gato(), "Java", T["sombra"], -44)}</g>'
        + f'<g transform="translate(362 226) rotate(10) scale(.9)">{carta(desenho_trofeu(), "1º", T["cor"], 48)}</g>'
        + f'<g transform="translate(230 208) rotate(-2) scale(1.06)">{carta(desenho_mascara(), "Full stack", T["fundo"])}</g>'
        + nome1 + nome2
        + '<g transform="rotate(-2 660 366)">'
        + poli([(470, 338), (892, 334), (880, 390), (478, 386)], T["papel"])
        + texto("Engenheiro de software full stack", 680, 374, 34, T["fundo"], CORPO, "meio", 388)
        + "</g>")
    css = ("@keyframes l{0%{transform:scale(1.3) rotate(10deg)}100%{transform:none}}"
           "@keyframes r{to{transform:rotate(360deg)}}"
           ".l{transform-box:fill-box;transform-origin:center;animation:l .28s cubic-bezier(.2,1.4,.5,1) both}"
           ".r{transform-origin:215px 215px;animation:r 120s linear infinite}")
    salvar("banner", w, h, corpo, "Cauê Sobral, engenheiro de software full stack", css)


def titulo(arquivo, s, semente):
    rng = random.Random(semente)
    letras, fim = recorte(s.upper(), 62, 82, 54, rng)
    corpo = (poli([(8, 46), (fim + 28, 18), (fim + 6, 100), (30, 108)], T["cor"])
             + poli([(20, 40), (fim + 14, 32), (fim + 30, 86), (10, 98)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
             + estrela(36, 68, 20, T["papel"], -12) + letras)
    salvar(arquivo, 1000, 118, corpo, s)


def botao(arquivo, rotulo, ic, invertido=False):
    f, t = (T["papel"], T["fundo"]) if invertido else (T["cor"], T["papel"])
    corpo = (poli([(10, 20), (316, 10), (308, 82), (20, 88)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
             + poli([(16, 12), (304, 18), (312, 72), (8, 78)], f))
    x = 32
    corpo += icone(ic, x, 28, 36, t) if ic else estrela(x + 18, 47, 22, t, -10)
    corpo += texto(rotulo, 84, 59, 37, t, CORPO, max_larg=212)
    salvar(arquivo, 324, 94, corpo, rotulo)


def projeto(arquivo, nome, linhas, stack, semente, cor=None):
    rng = random.Random(semente)
    h = 250
    letras, fim = recorte(nome.upper(), 46, 88, 62, rng)
    corpo = (poli([(6, 22), (994, 4), (984, 240), (22, 246)], cor or T["cor"])
             + poli([(18, 12), (982, 20), (992, 226), (8, 236)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
             + reticula(800, 30, 13, 8, 14, cor or T["cor"], -1) + letras)
    for i, l in enumerate(linhas):
        corpo += texto(l, 46, (138 if len(linhas) > 1 else 152) + i * 35, 35, T["papel"], CORPO, max_larg=900)
    x = 46
    for s in stack:
        lw = largura(s, CORPO, 26) + 24
        corpo += poli([(x, 186), (x + lw, 183), (x + lw - 4, 218), (x + 3, 220)], T["papel"])
        corpo += texto(s, x + 12, 211, 26, T["fundo"], CORPO)
        x += lw + 10
    assert x < 980, (nome, x)
    salvar(arquivo, 1000, h, corpo, nome)


def tecnologias():
    grupos = [
        ("Linguagens", [("openjdk", "Java"), ("typescript", "TypeScript"), ("python", "Python"), ("javascript", "JavaScript"), ("cplusplus", "C++"), ("c", "C")]),
        ("Back-end", [("spring", "Spring"), ("hibernate", "Hibernate"), ("apachemaven", "Maven"), ("fastapi", "FastAPI"), ("pydantic", "Pydantic"), ("rabbitmq", "RabbitMQ")]),
        ("Front-end", [("react", "React"), ("reactquery", "React Query"), ("tailwindcss", "Tailwind"), ("vite", "Vite")]),
        ("Dados", [("postgresql", "PostgreSQL"), ("mysql", "MySQL"), ("mongodb", "MongoDB")]),
        ("Qualidade", [("pytest", "pytest"), ("vitest", "Vitest"), ("playwright", "Playwright"), ("sonarqube", "SonarQube"), ("ruff", "Ruff"), ("biome", "Biome")]),
        ("Infra", [("docker", "Docker"), ("githubactions", "Actions"), ("vercel", "Vercel"), ("prometheus", "Prometheus"), ("grafana", "Grafana")]),
        ("Ferramentas", [("claudecode", "Claude Code"), ("git", "Git"), ("github", "GitHub"), ("intellijidea", "IntelliJ"), ("visualstudiocode", "VS Code"), ("postman", "Postman"), ("eclipseide", "Eclipse")]),
    ]
    rng = random.Random(5)
    passo, h = 122, 30 + 122 * len(grupos) + 14
    corpo = (poli([(4, 24), (996, 6), (988, h - 4), (18, h - 14)], T["cor"])
             + poli([(16, 12), (984, 20), (994, h - 20), (8, h - 6)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"'))
    for i, (nome, itens) in enumerate(grupos):
        y = 34 + i * passo
        par = i % 2 == 0
        corpo += poli([(12, y + 26), (212, y + 18), (196, y + 82), (12, y + 78)], T["cor"] if par else T["papel"])
        corpo += texto(nome, 32, y + 64, 36, T["papel"] if par else T["fundo"], ANTON, max_larg=158)
        for k, (ic, rot) in enumerate(itens):
            cx = 270 + k * 109
            j = lambda: rng.uniform(-5, 5)
            q = [(cx - 33 + j(), y + 6 + j()), (cx + 33 + j(), y + 6 + j()), (cx + 33 + j(), y + 72 + j()), (cx - 33 + j(), y + 72 + j())]
            corpo += poli([(a + 5, b + 5) for a, b in q], T["cor"]) + poli(q, T["papel"])
            corpo += icone(ic, cx - 21, y + 18, 42, T["fundo"])
            corpo += texto(rot, cx, y + 104, 26, T["papel"], CORPO, "meio", 98)
    salvar("tecnologias", 1000, h, corpo, "Tecnologias")


def conquistas():
    corpo = ""
    blocos = [(0, "XVIII Maratona de", "Programação Santo Scuderi"), (500, "Maratona de Programação", "SBC, sede Santos")]
    for i, (x, a, b) in enumerate(blocos):
        f, t, d = (T["cor"], T["papel"], T["fundo"]) if i == 0 else (T["papel"], T["fundo"], T["cor"])
        corpo += poli([(x + 6, 28), (x + 492, 10), (x + 484, 196), (x + 20, 206)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
        corpo += poli([(x + 14, 16), (x + 484, 24), (x + 492, 186), (x + 8, 196)], f)
        corpo += estrela(x + 98, 108, 96, d, -8 + i * 18)
        corpo += texto("1º", x + 98, 134, 72, T["papel"], ANTON, "meio")
        corpo += texto("lugar em 2025", x + 206, 84, 42, t, ANTON)
        corpo += texto(a, x + 206, 126, 31, t, CORPO, max_larg=272)
        corpo += texto(b, x + 206, 160, 31, t, CORPO, max_larg=272)
    corpo += poli([(6, 232), (994, 224), (984, 300), (18, 306)], T["cor"])
    corpo += poli([(16, 224), (984, 230), (992, 292), (8, 298)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
    corpo += estrela(52, 261, 22, T["papel"], -10)
    corpo += texto("Representante de sala titular do 1º ao 4º semestre", 92, 273, 35, T["papel"])
    salvar("conquistas", 1000, 312, corpo, "Dois primeiros lugares em maratonas de programação em 2025 e representante de sala")


def formacao():
    blocos = [("Universidade Católica de Santos", "Ciência da Computação, 5º semestre"),
              ("Programa de Formação AGER", "Concluído")]
    corpo = ""
    for i, (nome, det) in enumerate(blocos):
        y = i * 142
        f, t, d = (T["cor"], T["papel"], T["fundo"]) if i == 0 else (T["papel"], T["fundo"], T["cor"])
        corpo += poli([(6, y + 24), (994, y + 8), (984, y + 130), (20, y + 136)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
        corpo += poli([(14, y + 12), (984, y + 20), (992, y + 122), (8, y + 128)], f)
        corpo += estrela(74, y + 70, 42, d, -8 + i * 18)
        corpo += texto(nome, 140, y + 68, 44, t, ANTON)
        corpo += texto(det, 140, y + 106, 34, t)
    salvar("formacao", 1000, 284, corpo, "Formação")


def rodape():
    s = T["frase"]
    lw = largura(s, ITALICO, 64)
    corpo = (poli([(0, 60), (1000, 26), (1000, 54), (0, 88)], T["cor"])
             + poli([(960 - lw - 60, 14), (976, 4), (964, 92), (960 - lw - 40, 102)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"')
             + estrela(960 - lw - 60, 58, 40, T["papel"], 10) + estrela(960 - lw - 60, 58, 25, T["cor"], 10)
             + texto(s, 945, 74, 64, T["papel"], ITALICO, "fim"))
    salvar("rodape", 1000, 108, corpo, s)


# ---------- estatísticas ----------

def buscar_dias():
    q = "query($u:String!){user(login:$u){contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": q, "variables": {"u": USUARIO}}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.load(r)
    if resp.get("errors"):
        raise SystemExit(f"GraphQL: {resp['errors']}")
    cal = resp["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    return [[(d["date"], d["contributionCount"]) for d in s["contributionDays"]] for s in cal["weeks"]]


def maior_sequencia(valores):
    melhor = atual = 0
    for v in valores:
        atual = atual + 1 if v else 0
        melhor = max(melhor, atual)
    return melhor


def estatisticas(semanas):
    valores = [n for s in semanas for _, n in s]
    numeros = [(sum(valores), "contribuições em 12 meses"), (sum(v > 0 for v in valores), "dias ativos"),
               (maior_sequencia(valores), "dias seguidos, o recorde")]
    h = 330
    corpo = (poli([(4, 26), (996, 6), (986, h - 4), (20, h - 16)], T["cor"])
             + poli([(16, 12), (984, 22), (994, h - 22), (8, h - 6)], T["fundo"], f'stroke="{T["papel"]}" stroke-width="3"'))
    for i, (n, rot) in enumerate(numeros):
        cx = 180 + i * 320
        corpo += texto(f"{n:,}".replace(",", "."), cx, 118, 92, T["papel"] if i else T["cor"], ANTON, "meio")
        corpo += texto(rot, cx, 156, 31, T["papel"], CORPO, "meio", 290)
    somas = [sum(n for _, n in s) for s in semanas]
    teto, larg = max(max(somas), 1), 920 / len(somas)
    for i, v in enumerate(somas):
        # raiz quadrada: uma semana de pico não achata as demais
        a = 4 + 78 * math.sqrt(v / teto)
        x = 40 + i * larg
        corpo += poli([(x + 2, 272 - a), (x + larg - 2, 272 - a - (3 if v else 0)), (x + larg - 3, 272), (x + 1, 272)],
                      T["cor"] if v else "#4A4A4A")
    meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
    ultimo = -9
    for i, s in enumerate(semanas):
        d = date.fromisoformat(s[0][0])
        if d.day <= 7 and i - ultimo > 3 and i < len(semanas) - 2:
            corpo += texto(meses[d.month - 1], 40 + i * larg, 300, 26, T["papel"], CORPO)
            ultimo = i
    salvar("estatisticas", 1000, h, corpo, f"{numeros[0][0]} contribuições nos últimos 12 meses")


def tudo():
    banner()
    for arq, s, sem in [("t-projetos", "Projetos", 3), ("t-tecnologias", "Tecnologias", 8),
                        ("t-formacao", "Formação", 33), ("t-conquistas", "Conquistas", 21), ("t-atividade", "Atividade", 14)]:
        titulo(arq, s, sem)
    botao("b-linkedin", "LinkedIn", "linkedin")
    botao("b-repos", "Repositórios", "github", True)
    botao("b-demo", "Ver HarborFlow", None)
    projeto("p-harborflow", "HarborFlow", ["Ajuda o operador portuário a decidir qual navio", "atracar, em qual berço e quando."],
            ["Python", "FastAPI", "React", "TypeScript", "MongoDB", "RabbitMQ", "Docker"], 4)
    projeto("p-vitalis", "Vitalis", ["Gestão de clínicas médicas, com fila de prioridade", "pelo protocolo de Manchester."],
            ["Java 17", "Spring Boot", "Spring Security", "PostgreSQL", "React"], 9)
    projeto("p-screenmatch", "ScreenMatch", ["API de séries: busca os dados na OMDb, guarda no", "PostgreSQL e lista as melhores e os lançamentos."],
            ["Java 17", "Spring Boot", "Spring Data JPA", "PostgreSQL", "Maven"], 16)
    tecnologias()
    formacao()
    conquistas()
    rodape()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tema", choices=TEMAS, default="p3")
    ap.add_argument("--stats", action="store_true", help="gera só assets/estatisticas.svg")
    ap.add_argument("--saida", type=Path, default=SAIDA)
    args = ap.parse_args()
    T.update(TEMAS[args.tema])
    SAIDA = args.saida
    estatisticas(buscar_dias()) if args.stats else tudo()
