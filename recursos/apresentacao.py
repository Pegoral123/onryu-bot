"""Apresentação de novato (regra 7: ninguém entra escondido).

1. Entrou no servidor: ganha o cargo Recruta e é chamado no #apresentação.
2. Clica no botão e preenche a ficha. No fim aparecem os primeiros passos, só pra ela.
3. Clica em "Li e aceito", e só aí a ficha sai. O nick e o ID do jogo viram o apelido dela no servidor.
4. Depois da call, a liderança clica em "Já se apresentou em call" e diz quem chamou: a pessoa
   vira Lutador, e a carteirinha dela sai no #geral.

Quem já é do clã também pode preencher: não passa pelo aceite, e a carteirinha sai junto com a ficha.
Preencher de novo abre o formulário com o que já tinha e atualiza a mesma ficha.
Não usa banco de dados. Tudo que o bot precisa lembrar está na própria ficha, até o dia do aceite.
"""
import asyncio
import contextlib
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
from recursos.comum import (Corrigir, achar, agora, cargos_de, com_ponto, e_lideranca, emojis_de, separar_apelido,
                            tem_botao, valor)

CANAL = "apresentação"
CANAL_DO_ANUNCIO = "geral"
CARGO_DE_ENTRADA = "Recruta"
CARGO_DE_MEMBRO = "Lutador"

# Os campos da ficha. É por estes nomes que o bot relê uma ficha antiga.
ID, ANOS, HORARIO, MANDA_BEM = "ID no jogo", "Anos de prisão", "Horário", "Manda bem em"
ACEITOU, QUEM_CHAMOU = "Leu e aceitou", "Quem chamou"

# id da pessoa -> (respostas, boas-vindas): ficha preenchida que ainda espera o "Li e aceito". Se o bot reiniciar
# nesse meio tempo, ela preenche de novo.
RASCUNHOS = {}

AMARELO, VERDE = visual.AMARELO, visual.VERDE
UMA_POR_VEZ = asyncio.Lock()  # cada desenho usa uns 20 MB, e hospedagem grátis dá 100 MB pro bot todo

log = logging.getLogger("onryu")


def e_membro(membro):
    return chave(CARGO_DE_MEMBRO) in cargos_de(membro) or e_lideranca(membro)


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


async def fichas(canal):
    """{id da pessoa: mensagem da ficha}, a mais nova de cada um."""
    achadas = {}
    async for mensagem in canal.history(limit=1000):
        if mensagem.author.id == canal.guild.me.id and mensagem.embeds:
            if dono := re.match(r"<@!?(\d+)>", mensagem.embeds[0].description or ""):
                achadas.setdefault(int(dono[1]), mensagem)
    return achadas


# ---------------------------------------------------------------- apelido e carteirinha
def apelido_com_id(nick, numero):
    """O Discord aceita 32 letras. Se não couber, quem encurta é o nick: o ID cortado não serve pra nada."""
    fim = f" | {numero}"
    cabe = 32 - len(fim)
    return (nick if len(nick) <= cabe else nick[:cabe - 1].rstrip() + "…") + fim


async def trocar_apelido(membro, apelido):
    """Devolve False se o Discord não deixar."""
    if membro.nick == apelido:
        return True
    if membro.id == membro.guild.owner_id:  # no dono do servidor o Discord nunca deixa
        return False
    try:
        await membro.edit(nick=apelido, reason="Nick e ID da ficha")
        return True
    except discord.HTTPException as erro:
        log.warning("Não troquei o apelido de %s pra %s (%s). O cargo do bot precisa de 'Gerenciar "
                    "apelidos' e tem que estar acima do cargo da pessoa.", membro, apelido, erro)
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
        coluna = [(nome, limpar(valor(ficha, nome) or "")) for nome in (ID, ANOS, HORARIO)]
        foto = await foto_de(membro)
        async with UMA_POR_VEZ:
            imagem = await asyncio.to_thread(  # desenhar segura o bot por um instante; assim ele não para
                desenhar, foto, limpar(ficha.title) or limpar(membro.name),
                limpar(valor(ficha, MANDA_BEM) or "") or "um pouco de tudo",
                [(nome, texto.strip("`")) for nome, texto in coluna if texto])
    except Exception:
        log.exception("Não consegui fazer a carteirinha de %s", membro)
        return None
    return discord.File(io.BytesIO(imagem), "carteirinha.png", description=f"Carteirinha de {ficha.title}")


async def com_carteirinha(membro, ficha):
    """Põe a carteirinha na ficha, se a pessoa for do clã. Devolve os arquivos que vão junto da mensagem."""
    imagem = await carteirinha(membro, ficha) if e_membro(membro) else None
    if imagem is None:
        ficha.set_thumbnail(url=membro.display_avatar.url).set_image(url=None)
        return []
    ficha.set_thumbnail(url=None).set_image(url=f"attachment://{imagem.filename}")
    return [imagem]


async def mudar_anos(membro, mensagem, anos):
    """Troca só os anos de prisão numa ficha que já existe."""
    ficha = mensagem.embeds[0]
    nomes = [campo.name for campo in ficha.fields]
    if ANOS in nomes:
        ficha.set_field_at(nomes.index(ANOS), name=ANOS, value=com_ponto(anos))
    else:
        ficha.insert_field_at(0, name=ANOS, value=com_ponto(anos))
    await mensagem.edit(attachments=await com_carteirinha(membro, ficha), embed=ficha)


# ---------------------------------------------------------------- formulário
def respostas_de(ficha):
    """O que a pessoa pôs na última ficha, pra ela só mudar o que mudou."""
    return {"nick": ficha.title, "numero": (valor(ficha, ID) or "").strip("`"), "horario": valor(ficha, HORARIO),
            "anos": valor(ficha, ANOS), "manda_bem": valor(ficha, MANDA_BEM)}


def ler_anos(texto):
    """Aceita "41", "41 anos" e "1.204". Devolve None se não der pra saber qual é o número."""
    achado = re.fullmatch(r"[^0-9]*([0-9][0-9.]*)[^0-9]*", texto)
    return int(achado[1].replace(".", "")) if achado else None


def conferir(respostas):
    """Devolve (ID, anos, None) ou (None, None, o que tá errado)."""
    numero, anos = re.sub(r"[^0-9]", "", respostas["numero"]), ler_anos(respostas["anos"])
    if not all(respostas.values()):
        return None, None, "Ficou campo vazio."
    if len(numero) < 8:
        return None, None, "O ID do jogo é só número, com 8 ou mais."
    if anos is None:
        return None, None, "Em \"Anos de prisão\", põe só o número."
    return numero, anos, None


class Ficha(ui.Modal, title="Ficha do clã"):  # o Discord só aceita 5 campos por formulário
    nick = ui.Label(text="Nick no jogo", component=ui.TextInput(max_length=32),
                    description="Igual tá no ROB RUN. Ele vira teu apelido aqui, junto do ID.")
    numero = ui.Label(text=ID, component=ui.TextInput(min_length=8, max_length=20, placeholder="Ex.: 10482736"),
                      description="O número de convidar pro grupo. Dá pra copiar no jogo e colar aqui.")
    horario = ui.Label(text="Horário que joga",
                       component=ui.TextInput(max_length=30, placeholder="Ex.: de noite, depois das 20h"))
    anos = ui.Label(text=ANOS, component=ui.TextInput(max_length=15, placeholder="Ex.: 41"),
                    description="Quantos você já pegou no jogo. Tá começando agora? Põe 0.")
    manda_bem = ui.Label(text="No que você manda bem",
                         component=ui.TextInput(max_length=40, placeholder="Ex.: trocar tiro e fugir de carro"))

    def __init__(self, convite=None, antes=None):
        """convite: a mensagem de boas-vindas, apagada depois da ficha. antes: o que já vem preenchido."""
        super().__init__()
        self.convite = convite
        for nome, texto in (antes or {}).items():
            if texto:
                campo = getattr(self, nome).component
                campo.default = texto[:campo.max_length]

    async def on_submit(self, interacao):
        respostas = {nome: " ".join(getattr(self, nome).component.value.split())
                     for nome in ("nick", "numero", "horario", "anos", "manda_bem")}
        numero, anos, erro = conferir(respostas)
        if erro:
            await interacao.response.send_message(f"{erro} O resto tá guardado, é só corrigir.", ephemeral=True,
                                                  view=Corrigir(lambda: Ficha(self.convite, respostas)))
            return
        membro = interacao.user
        canal = achar(interacao.guild.text_channels, CANAL)
        if canal is None:
            await interacao.response.send_message(f"Não achei o canal #{CANAL}.", ephemeral=True)
            return
        await interacao.response.defer(ephemeral=True)
        if e_membro(membro) or await ja_aceitou(membro, canal):
            await interacao.followup.send(await enviar(membro, canal, respostas, self.convite), ephemeral=True)
            return
        RASCUNHOS[membro.id] = respostas, self.convite
        await interacao.followup.send("Falta só isto pra tua ficha ir pra liderança. Lê e clica no botão:",
                                      embed=primeiros_passos(interacao.guild), ephemeral=True,
                                      view=visual.atalhos(emojis_de(interacao.guild), visual.LI_E_ACEITO))


# ---------------------------------------------------------------- aceite e envio
def primeiros_passos(servidor):
    """O que o novato lê e aceita no fim da ficha. O texto é o textos/primeiros_passos.md."""
    ids = {c["nome"]: canal.id for c in CANAIS if (canal := achar(servidor.text_channels, c["nome"]))}
    texto = texto_do_canal({"texto": "primeiros_passos.md", "ve": "todos"}, ids)
    return discord.Embed(title="Primeiros passos", description=texto, colour=AMARELO)


async def ja_aceitou(membro, canal):
    """Novato que refaz a ficha não precisa aceitar de novo."""
    antiga = await ficha_de(membro, canal)
    return bool(antiga and valor(antiga.embeds[0], ACEITOU))


async def enviar(membro, canal, respostas, convite, aceitou=False):
    """Manda a ficha, ou atualiza a que já existe, e troca o apelido. Devolve o que responder pra pessoa."""
    numero, anos, _ = conferir(respostas)
    ja_e_do_cla = e_membro(membro)
    antiga = await ficha_de(membro, canal)
    ficha = antiga.embeds[0] if antiga else discord.Embed(
        colour=VERDE if ja_e_do_cla else AMARELO,
        description=f"{membro.mention} é do clã." if ja_e_do_cla else f"{membro.mention} quer entrar no clã.")
    ficam = {nome: valor(ficha, nome) for nome in (ACEITOU, QUEM_CHAMOU)}
    if aceitou:
        ficam[ACEITOU] = f"<t:{int(agora().timestamp())}:f>"
    ficha.title = respostas["nick"]
    ficha.clear_fields()
    ficha.add_field(name=ID, value=f"`{numero}`")
    ficha.add_field(name=ANOS, value=com_ponto(anos))
    ficha.add_field(name=HORARIO, value=respostas["horario"])
    ficha.add_field(name=MANDA_BEM, value=respostas["manda_bem"])
    for nome, texto in ficam.items():
        if texto:
            ficha.add_field(name=nome, value=texto)

    apelido = apelido_com_id(respostas["nick"], numero)
    apelido_ok = await trocar_apelido(membro, apelido)
    arquivos = await com_carteirinha(membro, ficha)
    if antiga:  # preencheu de novo: atualiza, não duplica
        await antiga.edit(embed=ficha, attachments=arquivos)
    elif ja_e_do_cla:
        await canal.send(embed=ficha, files=arquivos)
    else:
        await canal.send(embed=ficha, view=botoes_da_ficha(membro.id))
    RASCUNHOS.pop(membro.id, None)
    if convite and not convite.pinned:
        with contextlib.suppress(discord.NotFound):  # já tinha apagado numa ficha anterior
            await convite.delete()

    bonito = discord.utils.escape_markdown(apelido)
    resposta = "Ficha atualizada." if antiga else "Ficha enviada."
    if apelido_ok:
        resposta += f" Teu apelido aqui agora é **{bonito}**."
    elif membro.id == membro.guild.owner_id:
        resposta += (f" Você é o dono do servidor, e nele o Discord não deixa bot mexer no apelido. Põe "
                     f"**{bonito}** na mão: clica no nome do servidor e vai em Editar perfil do servidor.")
    else:
        resposta += (f" Só não consegui trocar teu apelido. Põe **{bonito}** você mesmo, "
                     "pra galera saber quem fala na call.")
    if not ja_e_do_cla:
        resposta += " Agora é só se apresentar pro clã em call."
    return resposta


class BotaoDoAceite(ui.Button):
    def __init__(self):
        super().__init__(label="Li e aceito", custom_id=visual.BOTAO_DO_ACEITE)

    async def callback(self, interacao):
        membro, canal = interacao.user, achar(interacao.guild.text_channels, CANAL)
        rascunho = RASCUNHOS.pop(membro.id, None)  # já tira daqui: dois cliques seguidos não mandam duas fichas
        if rascunho is None:
            await interacao.response.edit_message(
                content=f"Essa ficha já foi, ou o bot reiniciou no meio. Se ela não apareceu no #{CANAL}, clica em "
                        "**Preencher ficha** de novo.", embed=None, view=None)
            return
        await interacao.response.defer()
        try:
            resposta = await enviar(membro, canal, *rascunho, aceitou=True)
        except Exception:
            RASCUNHOS[membro.id] = rascunho  # o botão continua ali, pra pessoa tentar de novo
            await interacao.followup.send("Não consegui mandar tua ficha. Espera um pouco e clica de novo.",
                                          ephemeral=True)
            raise
        await interacao.edit_original_response(content=resposta, embed=None, view=None)


# ---------------------------------------------------------------- botões
class BotaoDaFicha(ui.Button):
    def __init__(self, emoji=None):
        super().__init__(label="Preencher ficha", style=discord.ButtonStyle.success,
                         custom_id=visual.BOTAO_DA_FICHA, emoji=emoji)

    async def callback(self, interacao):
        antes, _ = RASCUNHOS.get(interacao.user.id, ({}, None))
        canal = achar(interacao.guild.text_channels, CANAL)
        if canal and not antes:
            # O Discord só espera 3 segundos. Se procurar a ficha antiga demorar, abre vazia mesmo.
            with contextlib.suppress(asyncio.TimeoutError, discord.HTTPException):
                if antiga := await asyncio.wait_for(ficha_de(interacao.user, canal), 1.5):
                    antes = respostas_de(antiga.embeds[0])
        convite = interacao.message if interacao.channel == canal else None  # no menu não tem o que apagar
        await interacao.response.send_modal(Ficha(convite, antes))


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
        await interacao.response.send_modal(Liberacao(self.novato_id, interacao.message))


class Liberacao(ui.Modal, title="Liberar novato"):
    pessoa = ui.Label(text="Quem chamou", component=ui.UserSelect(
        placeholder="Escolhe a pessoa do clã", required=False, min_values=0),
        description="Ela responde pela indicação até o próximo wipe. Não sabe? Deixa vazio.")

    def __init__(self, novato_id, mensagem):
        super().__init__()
        self.novato_id, self.mensagem = novato_id, mensagem

    async def on_submit(self, interacao):
        await interacao.response.defer()
        servidor = interacao.guild
        quem = next(iter(self.pessoa.component.values), None)
        if quem and (quem.bot or quem.id == self.novato_id):
            await interacao.followup.send("Em \"Quem chamou\", escolhe outra pessoa do clã. Clica no botão de novo.",
                                          ephemeral=True)
            return
        # Com o formulário aberto, outro da liderança pode ter liberado antes.
        mensagem = await self.mensagem.channel.fetch_message(self.mensagem.id)
        if not tem_botao(mensagem, f"onryu:liberar:{self.novato_id}"):
            await interacao.followup.send("Outra pessoa da liderança já liberou.", ephemeral=True)
            return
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

        ficha = mensagem.embeds[0]
        ficha.colour = VERDE
        ficha.description = f"{membro.mention} é do clã."
        if quem and valor(ficha, QUEM_CHAMOU) is None:
            ficha.add_field(name=QUEM_CHAMOU, value=quem.mention)
        ficha.set_footer(text=f"Liberado por {separar_apelido(interacao.user)[0]}")
        ficha.timestamp = discord.utils.utcnow()
        await interacao.edit_original_response(embed=ficha, view=None)

        geral = achar(servidor.text_channels, CANAL_DO_ANUNCIO)
        if geral:
            texto = f"{membro.mention} se apresentou em call e agora é {CARGO_DE_MEMBRO}."
            if chamou := valor(ficha, QUEM_CHAMOU):
                texto += f" Quem chamou foi {chamou}, que responde pela indicação até o próximo wipe."
            await geral.send(texto, file=await carteirinha(membro, ficha),
                             view=visual.atalhos(emojis_de(servidor), visual.MEUS_AVISOS, visual.ABRIR_MENU))


def botoes_da_ficha(novato_id):
    view = ui.View(timeout=None)
    view.add_item(Liberar(novato_id))
    return view


# ---------------------------------------------------------------- eventos
class Apresentacao(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Todo "Preencher ficha" e "Li e aceito" cai aqui: os das páginas e os das mensagens de antes de reiniciar.
        self.bot.add_view(ui.View(timeout=None).add_item(BotaoDaFicha()).add_item(BotaoDoAceite()))
        self.bot.add_dynamic_items(Liberar)

    @commands.Cog.listener()
    async def on_servidor_pronto(self):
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
            view=visual.montar_pagina(pagina, texto_do_canal(pagina, {}), {}, ""),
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
