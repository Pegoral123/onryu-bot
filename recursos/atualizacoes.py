"""Avisa no #atualizações quando o ROB RUN atualiza.

De 15 em 15 minutos o bot olha as notícias do jogo na Steam. Saiu "Update" ou "Hotfix" novo, ele traduz pelo
DeepL e posta no canal, com o link da nota original. Prêmio, promoção e comunicado ficam de fora.

Sem a chave do DeepL (DEEPL_KEY no .env), ou se ele falhar, a nota sai em inglês mesmo, pra não atrasar.
Quando a tradução funcionar, o bot troca o texto na mesma mensagem.
Não usa banco de dados: o que já saiu é o que tá no canal.
"""
import asyncio
import html
import logging
import os
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import NamedTuple
from xml.etree import ElementTree

import aiohttp
import discord
from discord import ui
from discord.ext import commands, tasks

import visual
from recursos.avisos import chamando
from recursos.comum import BRASILIA, achar

CANAL = "atualizações"
A_CADA = 15  # minutos
NOTICIAS = "https://store.steampowered.com/feeds/news/app/4262460/?l=brazilian"  # 4262460 é o ROB RUN
DEEPL = ["https://api-free.deepl.com", "https://api.deepl.com"]  # cada tipo de conta usa um endereço
QUEM_SOU = {"User-Agent": "OnryuBot (Discord)"}

# Pelo título. A Steam também tem uma etiqueta de patch, mas a Kefir só põe em parte das notas.
E_ATUALIZACAO = re.compile(r"update|hotfix|patch|atualiza|corre[cç]", re.I)
SO_O_TIPO = re.compile(r"(rob run\W*)?((small|minor|big|new)\s+)?(update|hotfix|patch(\s+notes)?)\W*", re.I)
ASSUNTO = ("Patch notes of ROB RUN, an online multiplayer game about heists, with robbers and cops. Players build "
           "bases, raid each other and lose their progress on every server wipe.")  # ajuda o DeepL a escolher a palavra

EM_INGLES, TRADUZIDA = "Nota original, em inglês", "Tradução automática do DeepL"
CABE = 4096  # letras numa mensagem dessas
CORTADA = "\n\nTem mais na nota completa, no botão aqui embaixo."

log = logging.getLogger("onryu")


class Nota(NamedTuple):
    titulo: str
    link: str
    quando: datetime
    texto: str  # em HTML, como a Steam manda
    imagem: str | None


class SemTraducao(Exception):
    """O DeepL não traduziu. Leva o código da resposta, pra saber se adianta tentar de novo."""
    MOTIVOS = {403: "ele não aceitou a DEEPL_KEY do .env", 429: "pedido demais ao mesmo tempo",
               456: "acabaram as letras da conta"}

    def __init__(self, codigo):
        super().__init__(self.MOTIVOS.get(codigo, f"ele respondeu com erro {codigo}"))
        self.codigo = codigo


# ---------------------------------------------------------------- Steam
async def ler_noticias(sessao):
    """As atualizações que estão na página do jogo, da mais velha pra mais nova."""
    async with sessao.get(NOTICIAS) as resposta:
        resposta.raise_for_status()
        feed = ElementTree.fromstring(await resposta.read())
    notas = []
    for item in feed.iter("item"):
        titulo, texto, capa = item.findtext("title", ""), item.findtext("description", ""), item.find("enclosure")
        if not E_ATUALIZACAO.search(titulo):
            continue
        desenho = re.search(r'<img[^>]+src="([^"]+)"', texto)
        notas.append(Nota(
            titulo.strip(), item.findtext("link").strip(), parsedate_to_datetime(item.findtext("pubDate")),
            enxugar(texto), capa.get("url") if capa is not None else desenho and desenho[1]))
    return sorted(notas, key=lambda nota: nota.quando)


def enxugar(texto):
    """Tira do HTML da Steam o que não vira texto. É o que vai pro DeepL."""
    texto = re.sub(r'<div class="bb_h(\d)">(.*?)</div>', r"<h\1>\2</h\1>", texto, flags=re.S)
    texto = re.sub(r"<img[^>]*>", "", texto)
    return re.sub(r'\s+(class|target|rel|style)="[^"]*"', "", texto)


class NoDiscord(HTMLParser):
    """Reescreve o HTML do jeito do Discord: "- " na lista, **negrito** e [link](endereço)."""
    MARCAS = {"b": "**", "strong": "**", "i": "*", "em": "*", "u": "__", "s": "~~", "strike": "~~",
              **{f"h{n}": "**" for n in range(1, 7)}}
    PARAGRAFOS = {"p", "div", "ul", "ol", "blockquote", *(f"h{n}" for n in range(1, 7))}
    QUEBRAM = PARAGRAFOS | {"br", "li", "tr", "hr"}

    def __init__(self, texto):
        super().__init__()
        self.linhas, self.linha = [], ""
        self.abertas = []  # [tag, o que vai antes, o que vai depois, onde começou na linha]
        self.listas = []  # uma por nível: None se for com traço, ou o número do último item
        self.marcador = ""
        self.feed(texto)
        self.close()
        self.virar()

    def __str__(self):
        return "\n".join(self.linhas).strip()

    def handle_starttag(self, tag, atributos):
        if tag in self.QUEBRAM:
            self.virar()
        if tag in ("ul", "ol"):
            if not self.listas and self.linhas and not self.linhas[-1]:
                self.linhas.pop()  # a lista fica colada na frase que apresenta ela
            self.listas.append(0 if tag == "ol" else None)
        elif tag == "li" and self.listas:
            if self.listas[-1] is not None:
                self.listas[-1] += 1
            self.marcador = "  " * (len(self.listas) - 1) + (f"{self.listas[-1]}. " if self.listas[-1] else "- ")
        elif tag in self.MARCAS:
            marca = self.MARCAS[tag] if self.MARCAS[tag] not in (a[1] for a in self.abertas) else ""
            self.abertas.append([tag, marca, marca, len(self.linha)])
        elif tag == "a":
            endereco = dict(atributos).get("href") or ""
            self.abertas.append([tag, *(("[", f"]({endereco})") if endereco.startswith("http") else ("", "")),
                                 len(self.linha)])

    def handle_endtag(self, tag):
        aberta = next((a for a in reversed(self.abertas) if a[0] == tag), None)
        if aberta:
            self.marcar(aberta)
            self.abertas.remove(aberta)
        if tag in self.QUEBRAM:
            self.virar()
        if tag in ("ul", "ol") and self.listas:
            self.listas.pop()
        if tag == "li":
            self.marcador = ""
        elif tag in self.PARAGRAFOS and not self.listas and self.linhas and self.linhas[-1]:
            self.linhas.append("")  # respiro entre um parágrafo e outro

    def handle_data(self, dado):
        self.linha += discord.utils.escape_markdown(dado)

    def marcar(self, aberta):
        """Põe a marca em volta do texto, sem os espaços da ponta: "** assim **" o Discord não entende."""
        _, antes, depois, inicio = aberta
        dentro = self.linha[inicio:]
        if miolo := dentro.strip():
            self.linha = self.linha[:inicio] + dentro.replace(miolo, antes + miolo + depois, 1)

    def virar(self):
        """Fecha a linha. O que ainda tava aberto, como um negrito, continua na próxima."""
        for aberta in reversed(self.abertas):
            self.marcar(aberta)
            aberta[3] = 0
        if texto := " ".join(self.linha.split()):
            self.linhas.append(self.marcador + texto)
            self.marcador = " " * len(self.marcador)
        self.linha = ""


def caber(texto):
    """Corta no fim de uma linha se passar do que o Discord aceita."""
    if len(texto) <= CABE:
        return texto
    limite = CABE - len(CORTADA)
    corte = texto.rfind("\n", 0, limite)
    return texto[:corte if corte > 0 else limite].rstrip() + CORTADA


# ---------------------------------------------------------------- DeepL
async def chamar_deepl(sessao, chave, caminho, corpo=None):
    """Uma chamada no DeepL. Devolve a resposta, ou levanta SemTraducao."""
    codigo = None
    for endereco in DEEPL:
        async with sessao.request("POST" if corpo else "GET", endereco + caminho, json=corpo,
                                  headers={"Authorization": f"DeepL-Auth-Key {chave}"}) as resposta:
            if resposta.status == 200:
                return await resposta.json()
            codigo = resposta.status
        if codigo != 403:  # 403 pode ser só a chave no endereço errado
            break
    raise SemTraducao(codigo)


# ---------------------------------------------------------------- mensagem
def dar_titulo(nota, traduzido=None):
    """"Update" e "Hotfix" não dizem nada: viram "Atualização de 29/12". Título que diz mais que isso fica."""
    if SO_O_TIPO.fullmatch(nota.titulo):
        tipo = "Hotfix" if "hotfix" in nota.titulo.lower() else "Atualização"
        return f"{tipo} de {nota.quando.astimezone(BRASILIA):%d/%m}"
    return (traduzido or nota.titulo)[:256]


def escrever_aviso(nota, traducao):
    """traducao: (título, texto) em português, ou None."""
    titulo, texto = traducao or (None, nota.texto)
    aviso = discord.Embed(title=dar_titulo(nota, titulo), url=nota.link, description=caber(str(NoDiscord(texto))),
                          colour=visual.AMARELO, timestamp=nota.quando)
    aviso.set_image(url=nota.imagem).set_footer(text=TRADUZIDA if traducao else EM_INGLES)
    return {"embed": aviso, "view": ui.View().add_item(ui.Button(label="Ver a nota na Steam", url=nota.link))}


class Atualizacoes(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.traduzidas = {}  # link da nota -> (título, texto)
        self.ja_foi = set()  # se a liderança apagar uma, ela não volta
        self.recusada = None  # chave que o DeepL não aceita mais: só adianta tentar com outra
        self.reclamou = {}

    async def cog_unload(self):
        self.olhar.cancel()

    @commands.Cog.listener()
    async def on_servidor_pronto(self):
        for servidor in self.bot.guilds:
            if achar(servidor.text_channels, CANAL) is None:
                print(f"Não achei o #{CANAL} em {servidor.name}. Abre o onryu.bat pra criar.")
        self.olhar.start()

    def reclamar(self, assunto, motivo):
        """Escreve no registro só quando o motivo muda, senão a mesma linha sairia de 15 em 15 minutos."""
        if motivo and self.reclamou.get(assunto) != motivo:
            log.warning(motivo)
        self.reclamou[assunto] = motivo

    @tasks.loop(minutes=A_CADA)
    async def olhar(self):
        canais = [canal for servidor in self.bot.guilds if (canal := achar(servidor.text_channels, CANAL))]
        if not canais:
            return
        motivo = None
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60), headers=QUEM_SOU) as sessao:
                notas = await ler_noticias(sessao)
                for canal in canais:
                    await self.atualizar(sessao, canal, notas)
        except (aiohttp.ClientError, asyncio.TimeoutError, ElementTree.ParseError) as erro:
            motivo = f"Não consegui ler as notícias do jogo na Steam ({erro or 'demorou demais'}). Sigo tentando."
        except discord.HTTPException as erro:
            motivo = f"Não consegui postar no #{CANAL} ({erro}). Sigo tentando."
        except Exception:  # um erro que ninguém previu não pode parar de olhar pra sempre
            log.exception("Erro ao olhar as atualizações do jogo")
        self.reclamar("olhar", motivo)

    async def atualizar(self, sessao, canal, notas):
        """Posta o que saiu depois da última do canal. Em canal novo vai só a mais recente."""
        postadas = {}
        async for mensagem in canal.history(limit=100):
            aviso = mensagem.embeds[0] if mensagem.embeds else None
            if mensagem.author.id == canal.guild.me.id and aviso and aviso.url and aviso.timestamp:
                postadas.setdefault(aviso.url, mensagem)
        if postadas:
            ultima = max(mensagem.embeds[0].timestamp for mensagem in postadas.values())
            novas = [nota for nota in notas if nota.quando > ultima and nota.link not in postadas]
        else:
            novas = notas[-1:]
        for nota in novas:
            if nota.link not in self.ja_foi:
                await canal.send(**chamando(canal.guild, "Atualização"),
                                 **escrever_aviso(nota, await self.traduzir(sessao, nota)))
                self.ja_foi.add(nota.link)
        for nota in notas:
            velha = postadas.get(nota.link)
            if velha and velha.embeds[0].footer.text == EM_INGLES and (traducao := await self.traduzir(sessao, nota)):
                await velha.edit(**escrever_aviso(nota, traducao))

    async def traduzir(self, sessao, nota):
        """(título, texto) em português, ou None se não deu."""
        chave = os.getenv("DEEPL_KEY", "").strip()
        if nota.link in self.traduzidas or not chave or chave == self.recusada:
            return self.traduzidas.get(nota.link)
        try:
            dados = await chamar_deepl(sessao, chave, "/v2/translate", {
                "text": [html.escape(nota.titulo), nota.texto], "target_lang": "PT-BR", "tag_handling": "html",
                "context": ASSUNTO})
        except (SemTraducao, aiohttp.ClientError, asyncio.TimeoutError) as erro:
            if isinstance(erro, SemTraducao) and erro.codigo in (403, 456):
                self.recusada = chave
            self.reclamar("traduzir", f"O DeepL não traduziu ({erro or 'demorou demais'}). A nota saiu em inglês.")
            return None
        self.reclamar("traduzir", None)
        titulo, texto = (traducao["text"] for traducao in dados["translations"])
        self.traduzidas[nota.link] = html.unescape(titulo), texto
        return self.traduzidas[nota.link]


async def setup(bot):
    await bot.add_cog(Atualizacoes(bot))
