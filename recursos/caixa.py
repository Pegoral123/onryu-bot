"""O caixa do clã (regra 3): registra a venda, separa a parte do clã, divide o resto e guarda o saldo.

No fim do #caixa fica um painel com o saldo e dois botões. "Registrar venda" é de qualquer um do clã, e
"Mexer no saldo" (gasto, entrada e acerto) é da liderança. O /caixa abre o mesmo painel em outro canal,
só pra quem digitou.

Não usa banco de dados. É como um extrato: toda mudança vira uma mensagem no #caixa com o saldo escrito,
e a mais nova é a que vale.
"""
import asyncio
import contextlib
import io
import logging
import re
import tempfile

import aiohttp
import discord
from discord import app_commands, ui
from discord.ext import commands

import visual
from recursos.apresentacao import UMA_POR_VEZ, e_membro
from recursos.carteirinha import (AMARELO, CREME, DIREITA, FUNDO, OSSO, Image, ImageDraw, escrever, escrever_nick,
                                  olho)
from recursos.comum import Corrigir, achar, com_ponto, e_lideranca, separar_apelido, tem_botao

CANAL = "caixa"
PARTE_DO_CLA = 20  # por cento
DISPUTAS = [("3v3", 50_000), ("6v6", 100_000), ("12v12", 200_000)]  # quanto o clã precisa ter pra pedir cada uma
MAIOR_PRINT = 10 * 2**20  # é o que o Discord deixa um bot mandar

SALDO = re.compile(r"Saldo do clã: (-?[0-9.]+)")
UMA_CONTA_POR_VEZ = asyncio.Lock()  # duas vendas juntas leriam o mesmo saldo
COLUNA, TRILHO = 650, (32, 36, 33)

log = logging.getLogger("onryu")


def ler_dinheiro(texto):
    """Aceita "100.000", "100k", "100 mil", "1,5kk" e "2 milhões". Devolve None se não der pra ter certeza."""
    achado = re.fullmatch(r"(?:r?\$)?([0-9]+(?:[.,][0-9]+)*)(k|mil|kk|m|mi|milh(?:ão|ao|ões|oes))?",
                          "".join(texto.lower().split()))
    if not achado:
        return None
    numero, vezes = achado[1], {None: 1, "k": 1000, "mil": 1000}.get(achado[2], 1_000_000)
    if re.fullmatch(r"[0-9]+|[0-9]{1,3}([.,][0-9]{3})+", numero):  # inteiro, com ou sem ponto de milhar
        return int(re.sub(r"[.,]", "", numero)) * vezes
    if vezes > 1 and re.fullmatch(r"[0-9]+[.,][0-9]+", numero):  # 1,5kk
        return round(float(numero.replace(",", ".")) * vezes)
    return None


async def ler_saldo(canal):
    async for mensagem in canal.history(limit=None):
        if mensagem.author.id == canal.guild.me.id:
            textos = [mensagem.content, *(caixa.footer.text or "" for caixa in mensagem.embeds)]
            if achados := SALDO.findall(" ".join(textos)):
                return int(achados[-1].replace(".", ""))  # o último, porque antes dele vem o nick de alguém
    return 0


# ---------------------------------------------------------------- painel
def desenhar_caixa(saldo):
    fundo = olho(None)
    ImageDraw.Draw(fundo).rectangle((860, 190, 1199, 320), fill=FUNDO)  # tira o logo, que cairia em cima do saldo
    arte = Image.new("RGB", (1200, 440), FUNDO)
    arte.paste(fundo.crop((0, 0, 1200, 560)).resize((900, 420), Image.Resampling.LANCZOS), (0, 10))
    caneta = ImageDraw.Draw(arte)
    escrever(arte, COLUNA, 72, "Saldo do clã", 495, 27, OSSO, menor=0)
    escrever_nick(arte, com_ponto(saldo), 178, 495, COLUNA, 104)
    for i, (nome, preco) in enumerate(DISPUTAS):
        base, banca = 262 + 62 * i, saldo >= preco
        cor = AMARELO if banca else OSSO
        escrever(arte, COLUNA, base, nome, 120, 32, CREME if banca else OSSO, menor=0)
        inicio, cheio = COLUNA + 132, round(150 * max(0, min(1, saldo / preco)))
        caneta.rounded_rectangle((inicio, base - 22, inicio + 150, base - 4), 9, fill=TRILHO)
        if cheio >= 18:  # menos que isso não dá nem a curva da ponta
            caneta.rounded_rectangle((inicio, base - 22, inicio + cheio, base - 4), 9, fill=cor)
        escrever(arte, DIREITA, base, "já dá" if banca else f"faltam {com_ponto(preco - saldo)}", 200, 28, cor,
                 menor=0, lado="r")
    saida = io.BytesIO()
    arte.save(saida, "PNG")
    return saida.getvalue()


async def painel(saldo):
    """A mensagem do painel. O saldo vai escrito embaixo da imagem, e é dali que o bot lê."""
    bancam = [nome for nome, preco in DISPUTAS if saldo >= preco]
    texto = f"-# Saldo do clã: {com_ponto(saldo)}. " + (
        f"Já banca {', '.join(bancam)}." if bancam else f"Ainda não banca nem {DISPUTAS[0][0]}.")
    try:
        async with UMA_POR_VEZ:
            imagem = await asyncio.to_thread(desenhar_caixa, saldo)
        arquivos = [discord.File(io.BytesIO(imagem), "caixa.png", description=texto[3:])]
    except Exception:
        log.exception("Não consegui desenhar o caixa")
        arquivos = []
    return {"content": texto, "files": arquivos, "view": botoes_do_painel()}


async def descer_painel(canal, saldo):
    """Põe um painel novo no fim do canal e tira o de antes."""
    novo = await canal.send(**await painel(saldo))
    async for mensagem in canal.history(limit=100, before=novo):
        if mensagem.author.id == canal.guild.me.id and tem_botao(mensagem, BotaoDeVenda.ID):
            await mensagem.delete()


async def lancar(interacao, canal, saldo, linha, conteudo=None, **mensagem):
    """Escreve uma linha no extrato, com o saldo que ficou, e atualiza o painel e o placar da lateral."""
    linha.set_footer(text=f"Por {separar_apelido(interacao.user)[0]} | Saldo do clã: {com_ponto(saldo)}")
    linha.timestamp = discord.utils.utcnow()
    await canal.send(conteudo, embed=linha, **mensagem)
    interacao.client.dispatch("placar_mudou")
    try:
        await descer_painel(canal, saldo)
    except discord.HTTPException as erro:  # a linha já foi, então o saldo tá certo. O painel se ajeita na próxima
        log.warning("O painel do caixa não atualizou (%s).", erro)


class Formulario(ui.Modal):
    async def on_error(self, interacao, erro):
        """É dinheiro: se quebrar no meio, a pessoa tem que saber, em vez de ver o bot pensando pra sempre."""
        log.error("Erro em \"%s\"", self.title, exc_info=erro)
        responder = interacao.followup.send if interacao.response.is_done() else interacao.response.send_message
        with contextlib.suppress(discord.HTTPException):
            await responder(f"Deu erro no meio. Olha no #{CANAL} se apareceu, antes de tentar de novo.",
                            ephemeral=True)


# ---------------------------------------------------------------- registrar venda
class Venda(Formulario, title="Registrar venda"):
    total = ui.Label(text="Total da venda", component=ui.TextInput(max_length=20, placeholder="Ex.: 100.000 ou 100k"))
    gente = ui.Label(text="Quem participou", component=ui.UserSelect(min_values=1, max_values=25, required=True),
                     description="Coleta e defesa ganham igual. Confere se tá todo mundo, você também.")
    print_da_venda = ui.Label(text="Print da venda", description="Se tiver.", component=ui.FileUpload(
        required=False, min_values=0, max_values=1))

    def __init__(self, total=None, gente=()):
        super().__init__()
        self.total.component.default = total
        self.gente.component.default_values = list(gente)[:25]

    async def on_submit(self, interacao):
        texto, canal = self.total.component.value, achar(interacao.guild.text_channels, CANAL)
        total, gente = ler_dinheiro(texto), [p for p in self.gente.component.values if not p.bot]
        erro = None
        if canal is None:
            erro = f"Não achei o canal #{CANAL}."
        elif not gente:
            erro = "Escolhe pelo menos uma pessoa do clã."
        elif not total or total < len(gente) or total > 10**12:
            erro = f"Não entendi o total \"{texto}\". Escreve tipo 100.000, 100k ou 1,5kk."
        if erro:
            await interacao.response.send_message(erro, ephemeral=True, view=Corrigir(lambda: Venda(texto, gente)))
            return
        await interacao.response.defer(ephemeral=True, thinking=True)

        cada = total * (100 - PARTE_DO_CLA) // 100 // len(gente)
        parte = total - cada * len(gente)  # o que sobra da divisão fica pro clã
        recibo = discord.Embed(title=f"Venda de {com_ponto(total)}", colour=visual.VERDE)
        recibo.add_field(name="Pra cada um", value=com_ponto(cada))
        recibo.add_field(name=f"Clã ({PARTE_DO_CLA}%)", value=com_ponto(parte))
        recibo.add_field(name="Participaram", value=str(len(gente)))
        arquivos, aviso = await self.pegar_print()
        async with UMA_CONTA_POR_VEZ:
            await lancar(interacao, canal, await ler_saldo(canal) + parte, recibo,
                         f"{com_ponto(cada)} pra cada: {' '.join(p.mention for p in gente)}", files=arquivos,
                         view=ui.View(timeout=None).add_item(Cancelar(parte, interacao.user.id)))
        await interacao.followup.send(f"Recibo no {canal.mention}: {com_ponto(parte)} pro clã e {com_ponto(cada)} "
                                      f"pra cada um.{aviso}", ephemeral=True)

    async def pegar_print(self):
        """O print pra ir junto do recibo. Sem ele a venda é registrada do mesmo jeito."""
        anexo = next(iter(self.print_da_venda.component.values), None)
        if anexo is None:
            return [], ""
        if not (anexo.content_type or "").startswith("image/"):
            return [], " O arquivo não era imagem, então ficou de fora. Manda o print embaixo do recibo."
        if anexo.size > MAIOR_PRINT:
            return [], f" O print passou de {MAIOR_PRINT // 2**20} MB, então ficou de fora. Manda embaixo do recibo."
        # Vai em pedaços pro disco: na memória, dois prints grandes já derrubavam o bot na hospedagem de 100 MB.
        arquivo = tempfile.SpooledTemporaryFile(max_size=2**16)
        try:
            async with aiohttp.ClientSession(raise_for_status=True) as sessao, sessao.get(anexo.url) as resposta:
                async for pedaco in resposta.content.iter_chunked(2**16):
                    arquivo.write(pedaco)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return [], " Não consegui pegar o print. Manda ele embaixo do recibo."
        arquivo.seek(0)
        return [discord.File(arquivo, anexo.filename)], ""


class BotaoDeVenda(ui.Button):
    ID = "onryu:venda"

    def __init__(self):
        super().__init__(label="Registrar venda", style=discord.ButtonStyle.success, custom_id=self.ID)

    async def callback(self, interacao):
        if not e_membro(interacao.user):
            await interacao.response.send_message("Só quem já é do clã registra venda.", ephemeral=True)
            return
        call = interacao.user.voice and interacao.user.voice.channel
        gente = [m for m in call.members if not m.bot] if call else [interacao.user]
        try:
            await interacao.response.send_modal(Venda(gente=gente))
        except discord.HTTPException as erro:
            log.warning("O Discord não aceitou o formulário com as pessoas já marcadas (%s). Abri sem elas.", erro)
            await interacao.response.send_modal(Venda())


# ---------------------------------------------------------------- cancelar venda
class Cancelar(ui.DynamicItem[ui.Button], template=r"onryu:cancelar:(?P<parte>\d+):(?P<autor>\d+)"):
    """A parte do clã e quem registrou vão dentro do botão, por isso ele funciona depois de reiniciar o bot."""

    def __init__(self, parte, autor_id):
        super().__init__(ui.Button(label="Cancelar venda", style=discord.ButtonStyle.secondary,
                                   custom_id=f"onryu:cancelar:{parte}:{autor_id}"))
        self.parte, self.autor_id = parte, autor_id

    @classmethod
    async def from_custom_id(cls, interacao, item, achado):
        return cls(int(achado["parte"]), int(achado["autor"]))

    async def interaction_check(self, interacao):
        if interacao.user.id == self.autor_id or e_lideranca(interacao.user):
            return True
        await interacao.response.send_message("Só quem registrou ou a liderança cancela.", ephemeral=True)
        return False

    async def callback(self, interacao):
        await interacao.response.send_modal(Cancelamento(self.parte, interacao.message))


class Cancelamento(Formulario, title="Cancelar venda"):
    motivo = ui.Label(text="O que deu errado", description="A parte do clã sai do saldo. Dá pra registrar de novo.",
                      component=ui.TextInput(max_length=100, placeholder="Ex.: digitei o total errado"))

    def __init__(self, parte, recibo):
        super().__init__()
        self.parte, self.recibo = parte, recibo

    async def on_submit(self, interacao):
        await interacao.response.defer(ephemeral=True, thinking=True)
        canal = self.recibo.channel
        async with UMA_CONTA_POR_VEZ:
            recibo = await canal.fetch_message(self.recibo.id)
            if not recibo.components:  # com o formulário aberto, outra pessoa cancelou antes
                await interacao.followup.send("Essa venda já tinha sido cancelada.", ephemeral=True)
                return
            venda = recibo.embeds[0]
            linha = discord.Embed(colour=visual.AMARELO, title=f"Cancelada: {venda.title}",
                                  description=self.motivo.component.value)
            venda.title, venda.colour = f"~~{venda.title}~~ cancelada", None
            await recibo.edit(embed=venda, view=None)
            await lancar(interacao, canal, await ler_saldo(canal) - self.parte, linha, reference=recibo)
        await interacao.followup.send("Cancelada, e o saldo já voltou.", ephemeral=True)


# ---------------------------------------------------------------- mexer no saldo
class Ajuste(Formulario, title="Mexer no saldo do clã"):
    TIPOS = {"gasto": "O clã gastou", "entrada": "Entrou dinheiro", "acerto": "O saldo certo é"}

    tipo = ui.Label(text="O que aconteceu", component=ui.Select())
    valor = ui.Label(text="Valor", component=ui.TextInput(max_length=20, placeholder="Ex.: 100.000 ou 100k"),
                     description="No wipe, escolhe \"O saldo certo é\" e põe 0.")
    motivo = ui.Label(text="Motivo", component=ui.TextInput(max_length=100, placeholder="Ex.: pedido do Banco, 12v12"))

    def __init__(self, tipo="gasto", valor=None, motivo=None):
        super().__init__()
        for chave, nome in self.TIPOS.items():
            self.tipo.component.add_option(label=nome, value=chave, default=chave == tipo)
        self.valor.component.default, self.motivo.component.default = valor, motivo

    async def on_submit(self, interacao):
        tipo, texto = self.tipo.component.values[0], self.valor.component.value
        motivo, valor = self.motivo.component.value, ler_dinheiro(texto)
        canal = achar(interacao.guild.text_channels, CANAL)
        if canal is None:
            await interacao.response.send_message(f"Não achei o canal #{CANAL}.", ephemeral=True)
            return
        refazer = Corrigir(lambda: Ajuste(tipo, texto, motivo))
        if valor is None or valor > 10**12 or (valor == 0 and tipo != "acerto"):
            await interacao.response.send_message(f"Não entendi o valor \"{texto}\". Escreve tipo 100.000, 100k ou "
                                                  "1,5kk.", ephemeral=True, view=refazer)
            return
        await interacao.response.defer(ephemeral=True, thinking=True)
        async with UMA_CONTA_POR_VEZ:
            antes = await ler_saldo(canal)
            if tipo == "gasto" and valor > antes:
                await interacao.followup.send(
                    f"O saldo aqui é {com_ponto(antes)}, não cobre {com_ponto(valor)}. Se no jogo tem mais, usa "
                    "\"O saldo certo é\" primeiro.", ephemeral=True, view=refazer)
                return
            depois = {"gasto": antes - valor, "entrada": antes + valor, "acerto": valor}[tipo]
            titulo = {"gasto": "Saiu", "entrada": "Entrou", "acerto": "Saldo acertado pra"}[tipo]
            linha = discord.Embed(title=f"{titulo} {com_ponto(valor)}", description=motivo, colour=visual.AZUL)
            await lancar(interacao, canal, depois, linha)
        await interacao.followup.send(f"Feito. O saldo do clã agora é {com_ponto(depois)}.", ephemeral=True)


class BotaoDeAjuste(ui.Button):
    def __init__(self):
        super().__init__(label="Mexer no saldo", style=discord.ButtonStyle.secondary, custom_id="onryu:ajuste")

    async def callback(self, interacao):
        if e_lideranca(interacao.user):
            await interacao.response.send_modal(Ajuste())
        else:
            await interacao.response.send_message("Só Oficial e Líder mexem no saldo. Pra venda, usa o outro botão.",
                                                  ephemeral=True)


def botoes_do_painel():
    return ui.View(timeout=None).add_item(BotaoDeVenda()).add_item(BotaoDeAjuste())


# ---------------------------------------------------------------- eventos e comando
class Caixa(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(botoes_do_painel())
        self.bot.add_dynamic_items(Cancelar)

    @commands.Cog.listener()
    async def on_servidor_pronto(self):
        for servidor in self.bot.guilds:
            canal = achar(servidor.text_channels, CANAL)
            if canal is None:
                print(f"Não achei o #{CANAL} em {servidor.name}. O caixa do clã fica sem painel.")
                continue
            async with UMA_CONTA_POR_VEZ:
                async for mensagem in canal.history(limit=100):
                    if mensagem.author.id == servidor.me.id and tem_botao(mensagem, BotaoDeVenda.ID):
                        break
                else:
                    await descer_painel(canal, await ler_saldo(canal))

    @app_commands.command(description="Mostra o saldo do clã e registra venda")
    async def caixa(self, interacao: discord.Interaction):
        canal = achar(interacao.guild.text_channels, CANAL)
        if canal is None or not e_membro(interacao.user):
            await interacao.response.send_message("O caixa é só pra quem já é do clã.", ephemeral=True)
            return
        await interacao.response.defer(ephemeral=True)
        await interacao.followup.send(**await painel(await ler_saldo(canal)), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Caixa(bot))
