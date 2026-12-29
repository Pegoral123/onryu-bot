"""Apresentação de novato (regra 7: ninguém entra escondido).

1. Entrou no servidor: ganha o cargo Recruta e é chamado no #apresentação.
2. Clica no botão e preenche a ficha. O nick do jogo vira o apelido dela no servidor.
3. Depois da call, a liderança clica em "Já se apresentou em call": a pessoa
   vira Lutador e a carteirinha dela sai no #geral, com quem indicou.

Quem já é do clã também pode preencher: a carteirinha sai junto com a ficha.
Não usa banco de dados. Tudo que o bot precisa lembrar está na própria ficha.
"""
import asyncio
import io
import logging
import re

import aiohttp
import discord
from discord import ui
from discord.ext import commands

import visual
from estrutura import CANAIS
from montar import chave, texto_do_canal
from recursos.carteirinha import desenhar, limpar

CANAL = "apresentação"
CANAL_DO_ANUNCIO = "geral"
CARGO_DE_ENTRADA = "Recruta"
CARGO_DE_MEMBRO = "Lutador"
LIDERANCA = ("Oficial", "Líder")

AMARELO, VERDE = visual.AMARELO, visual.VERDE

log = logging.getLogger("onryu")


def achar(itens, nome):
    return next((i for i in itens if chave(i.name) == chave(nome)), None)


def cargos_de(membro):
    return {chave(cargo.name) for cargo in membro.roles}


def e_lideranca(membro):
    return (membro.guild_permissions.manage_guild
            or any(chave(nome) in cargos_de(membro) for nome in LIDERANCA))


def e_membro(membro):
    return chave(CARGO_DE_MEMBRO) in cargos_de(membro) or e_lideranca(membro)


def botoes(componentes):
    """Os custom_id de todos os botões, mesmo dentro de caixa."""
    for item in componentes:
        if getattr(item, "custom_id", None):
            yield item.custom_id
        yield from botoes(getattr(item, "children", []))


def tem_botao(mensagem, custom_id):
    return custom_id in botoes(mensagem.components)


async def ficha_de(membro, canal):
    """A última ficha da pessoa. De quem não é do clã, só vale a que ainda espera a liderança."""
    async for mensagem in canal.history(limit=100):
        if mensagem.author.id != canal.guild.me.id or not mensagem.embeds:
            continue
        if tem_botao(mensagem, f"onryu:liberar:{membro.id}"):
            return mensagem
        if e_membro(membro) and (mensagem.embeds[0].description or "").startswith(membro.mention):
            return mensagem
    return None


def valor(ficha, nome):
    return next((campo.value for campo in ficha.fields if campo.name == nome), None)


# ---------------------------------------------------------------- apelido e carteirinha
async def trocar_apelido(membro, nick):
    """Põe o nick do jogo como apelido no servidor. Devolve False se o Discord não deixar."""
    if membro.nick == nick:
        return True
    try:
        await membro.edit(nick=nick, reason="Nick da ficha")
        return True
    except discord.HTTPException as erro:
        log.warning("Não troquei o apelido de %s pra %s (%s). O cargo do bot precisa de 'Gerenciar "
                    "apelidos' e tem que estar acima do cargo da pessoa. No dono do servidor o "
                    "Discord nunca deixa.", membro, nick, erro)
        return False


async def foto_de(membro):
    """A foto da pessoa, ou None: aí a carteirinha sai com o olho original da arte."""
    if not (membro.guild_avatar or membro.avatar):
        return None
    try:
        return await membro.display_avatar.replace(size=512, format="png").read()
    except (discord.HTTPException, aiohttp.ClientError, asyncio.TimeoutError):
        return None


async def carteirinha(membro, ficha):
    """A imagem da carteirinha, ou None. Se der errado, não trava a ficha nem a liberação."""
    try:
        achado = re.search(r"\d+", valor(ficha, "Quem chamou") or "")
        padrinho = membro.guild.get_member(int(achado.group())) if achado else None
        imagem = await asyncio.to_thread(  # desenhar segura o bot por um instante; assim ele não para
            desenhar, await foto_de(membro),
            limpar(ficha.title) or limpar(membro.name),
            " e ".join(valor(ficha, "Manda bem em").rsplit(", ", 1)),
            (limpar(padrinho.display_name) or limpar(padrinho.name)) if padrinho else "Saiu do servidor")
    except Exception:
        log.exception("Não consegui fazer a carteirinha de %s", membro)
        return None
    return discord.File(io.BytesIO(imagem), "carteirinha.png", description=f"Carteirinha de {ficha.title}")


# ---------------------------------------------------------------- formulário
class Ficha(ui.Modal, title="Ficha do novato"):
    nick = ui.Label(text="Nick no jogo", component=ui.TextInput(max_length=32),
                    description="Igual tá no ROB RUN. Ele vira teu apelido aqui, pra saberem quem fala na call.")
    padrinho = ui.Label(text="Quem te chamou",
                        component=ui.UserSelect(placeholder="Escolhe a pessoa", required=True))
    horario = ui.Label(text="Horário que joga",
                       component=ui.TextInput(max_length=80, placeholder="Ex.: de noite, depois das 20h"))
    manda_bem = ui.Label(text="No que você manda bem", component=ui.Select(
        placeholder="Pode marcar mais de um", min_values=1, max_values=4,
        options=[discord.SelectOption(label=x) for x in ("Banco", "Base", "Tiro", "Carro")]))

    def __init__(self, convite=None):
        super().__init__()
        self.convite = convite  # a mensagem de boas-vindas, apagada depois da ficha

    async def on_submit(self, interacao):
        membro, padrinho = interacao.user, self.padrinho.component.values[0]
        nick = " ".join(self.nick.component.value.split())
        erro = None
        if not nick:
            erro = "Faltou teu nick no jogo."
        elif padrinho.id == membro.id or padrinho.bot:
            erro = "Em \"Quem te chamou\", escolhe a pessoa do clã que te indicou."
        if erro:
            await interacao.response.send_message(f"{erro} Clica no botão e preenche de novo.", ephemeral=True)
            return
        canal = achar(interacao.guild.text_channels, CANAL)
        if canal is None:
            await interacao.response.send_message(f"Não achei o canal #{CANAL}.", ephemeral=True)
            return
        await interacao.response.defer(ephemeral=True)

        ja_e_do_cla = e_membro(membro)
        antiga = await ficha_de(membro, canal)
        ficha = antiga.embeds[0] if antiga else discord.Embed(
            colour=VERDE if ja_e_do_cla else AMARELO,
            description=f"{membro.mention} é do clã." if ja_e_do_cla else f"{membro.mention} quer entrar no clã.")
        ficha.title = nick
        ficha.set_thumbnail(url=membro.display_avatar.url).set_image(url=None).clear_fields()
        ficha.add_field(name="Quem chamou", value=padrinho.mention)
        ficha.add_field(name="Horário", value=self.horario.component.value)
        ficha.add_field(name="Manda bem em", value=", ".join(self.manda_bem.component.values))

        apelido_ok = await trocar_apelido(membro, nick)
        imagem = await carteirinha(membro, ficha) if ja_e_do_cla else None
        if imagem:
            ficha.set_thumbnail(url=None).set_image(url=f"attachment://{imagem.filename}")
        arquivos = [imagem] if imagem else []
        if antiga:  # preencheu de novo: atualiza, não duplica
            await antiga.edit(embed=ficha, attachments=arquivos)
        elif ja_e_do_cla:
            await canal.send(embed=ficha, files=arquivos)
        else:
            await canal.send(embed=ficha, view=botoes_da_ficha(membro.id))

        bonito = discord.utils.escape_markdown(nick)
        resposta = "Ficha atualizada." if antiga else "Ficha enviada."
        if apelido_ok:
            resposta += f" Teu apelido aqui agora é **{bonito}**."
        else:
            resposta += (f" Só não consegui trocar teu apelido. Põe **{bonito}** você mesmo, "
                         "pra galera saber quem fala na call.")
        if not ja_e_do_cla:
            resposta += " Agora é só se apresentar pro clã em call."
        await interacao.followup.send(resposta, ephemeral=True)
        if self.convite and not self.convite.pinned:
            await self.convite.delete()


# ---------------------------------------------------------------- botões
class BotaoDaFicha(ui.Button):
    def __init__(self, emoji=None):
        super().__init__(label="Preencher ficha", style=discord.ButtonStyle.success,
                         custom_id=visual.BOTAO_DA_FICHA, emoji=emoji)

    async def callback(self, interacao):
        await interacao.response.send_modal(Ficha(convite=interacao.message))


class Liberar(ui.DynamicItem[ui.Button], template=r"onryu:liberar:(?P<novato>\d+)"):
    """O id do novato vai dentro do botão, por isso ele funciona depois de reiniciar o bot."""

    def __init__(self, novato_id):
        super().__init__(ui.Button(label="Já se apresentou em call", style=discord.ButtonStyle.primary,
                                   custom_id=f"onryu:liberar:{novato_id}"))
        self.novato_id = novato_id

    @classmethod
    async def from_custom_id(cls, interacao, item, achado):
        return cls(int(achado["novato"]))

    async def interaction_check(self, interacao):
        if e_lideranca(interacao.user):
            return True
        await interacao.response.send_message("Só Oficial e Líder liberam novato.", ephemeral=True)
        return False

    async def callback(self, interacao):
        await interacao.response.defer()
        servidor = interacao.guild
        lutador = achar(servidor.roles, CARGO_DE_MEMBRO)
        recruta = achar(servidor.roles, CARGO_DE_ENTRADA)
        if lutador is None:
            await interacao.followup.send(f"Não achei o cargo {CARGO_DE_MEMBRO}.", ephemeral=True)
            return
        try:
            membro = servidor.get_member(self.novato_id) or await servidor.fetch_member(self.novato_id)
        except discord.NotFound:
            await interacao.followup.send("Essa pessoa já saiu do servidor.", ephemeral=True)
            return
        motivo = f"Apresentado em call, liberado por {interacao.user}"
        try:
            await membro.add_roles(lutador, reason=motivo)
            if recruta in membro.roles:
                await membro.remove_roles(recruta, reason=motivo)
        except discord.Forbidden:
            await interacao.followup.send(
                f"O Discord não deixou. Arrasta o cargo do bot pra cima de {CARGO_DE_MEMBRO} "
                "em Configurações do servidor > Cargos.", ephemeral=True)
            return

        ficha = interacao.message.embeds[0]
        ficha.colour = VERDE
        ficha.description = f"{membro.mention} é do clã."
        ficha.set_footer(text=f"Liberado por {interacao.user.display_name}")
        ficha.timestamp = discord.utils.utcnow()
        await interacao.edit_original_response(embed=ficha, view=None)

        geral = achar(servidor.text_channels, CANAL_DO_ANUNCIO)
        if geral:
            await geral.send(
                f"{membro.mention} se apresentou em call e agora é {CARGO_DE_MEMBRO}. Quem chamou foi "
                f"{valor(ficha, 'Quem chamou')}, que responde pela indicação até o próximo wipe.",
                file=await carteirinha(membro, ficha))


def botoes_da_ficha(novato_id):
    view = ui.View(timeout=None)
    view.add_item(Liberar(novato_id))
    return view


# ---------------------------------------------------------------- eventos
class Apresentacao(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.painel_conferido = False

    async def cog_load(self):
        # Religa os botões das mensagens antigas quando o bot reinicia.
        self.bot.add_view(ui.View(timeout=None).add_item(BotaoDaFicha()))
        self.bot.add_dynamic_items(Liberar)

    @commands.Cog.listener()
    async def on_ready(self):
        if self.painel_conferido:
            return
        self.painel_conferido = True
        for servidor in self.bot.guilds:
            if not servidor.me.guild_permissions.manage_nicknames:
                print(f"Em {servidor.name} o bot não pode trocar apelido. Liga 'Gerenciar apelidos' no cargo "
                      "dele, em Configurações do servidor > Cargos.")
            await self.garantir_painel(servidor)

    async def garantir_painel(self, servidor):
        """O onryu.bat já deixa a página com o botão fixada. Se alguém apagou, manda outra."""
        canal = achar(servidor.text_channels, CANAL)
        if canal is None:
            print(f"Não achei o #{CANAL} em {servidor.name}. Abre o onryu.bat pra montar o servidor.")
            return
        async for mensagem in canal.pins():
            if mensagem.author.id == self.bot.user.id and tem_botao(mensagem, visual.BOTAO_DA_FICHA):
                return
        pagina = next(c for c in CANAIS if c["nome"] == CANAL)
        mensagem = await canal.send(
            view=visual.montar_pagina(pagina, texto_do_canal(pagina, {}), {}, "", botao=BotaoDaFicha()),
            files=[discord.File(a) for a in visual.arquivos_da_pagina(pagina)])
        await mensagem.pin()

    @commands.Cog.listener()
    async def on_member_join(self, membro):
        if membro.bot:
            return
        recruta = achar(membro.guild.roles, CARGO_DE_ENTRADA)
        if recruta:
            await membro.add_roles(recruta, reason="Entrou no servidor")
        canal = achar(membro.guild.text_channels, CANAL)
        if canal:
            emoji = discord.utils.get(membro.guild.emojis, name="onryu_pessoa")
            await canal.send(view=visual.boas_vindas(membro, BotaoDaFicha(emoji)))


async def setup(bot):
    await bot.add_cog(Apresentacao(bot))
