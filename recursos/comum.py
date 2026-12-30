"""O que mais de um recurso usa: achar canal e cargo pelo nome, saber quem é da liderança, ler botão de mensagem
e guardar lista de gente na própria mensagem."""
import contextlib
import logging
import re
from datetime import datetime, timedelta, timezone

import discord
from discord import ui

from montar import botoes, chave

LIDERANCA = ("Oficial", "Líder")
BRASILIA = timezone(timedelta(hours=-3))  # hospedagem costuma rodar em outro fuso

log = logging.getLogger("onryu")


def agora():
    return datetime.now(BRASILIA)


def achar(itens, nome):
    return next((i for i in itens if chave(i.name) == chave(nome)), None)


def cargos_de(membro):
    return {chave(cargo.name) for cargo in membro.roles}


def e_lideranca(membro):
    return (membro.guild_permissions.manage_guild
            or any(chave(nome) in cargos_de(membro) for nome in LIDERANCA))


def separar_apelido(membro):
    """A ficha põe o ID do jogo no fim do apelido: "pegoral | 10482736" vira ("pegoral", "10482736")."""
    achado = re.fullmatch(r"(.+?)\s*\|\s*(\d{8,})", membro.display_name)
    return achado.groups() if achado else (membro.display_name, None)


def com_ponto(numero):
    return f"{numero:,}".replace(",", ".")  # 1204 vira 1.204


def limpo(texto):
    """Texto que alguém digitou, sem virar negrito nem chamar ninguém."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(texto))


# ---------------------------------------------------------------- mensagens do bot
def tem_botao(mensagem, custom_id):
    return custom_id in botoes(mensagem.components)


def valor(embed, nome):
    return next((campo.value for campo in embed.fields if campo.name == nome), None)


def quem_ta(embed, nome):
    """Os ids das pessoas num campo da mensagem. É assim que o bot lembra quem clicou, sem banco de dados."""
    return [int(numero) for numero in re.findall(r"<@!?(\d+)>", valor(embed, nome) or "")]


def anotar(embed, nome, ids, vazio="Ninguém ainda"):
    """Reescreve o campo com essas pessoas. Cabem 1024 letras num campo, o que dá umas 40."""
    texto = " ".join(f"<@{numero}>" for numero in ids[:40]) or vazio
    if len(ids) > 40:
        texto += f" e mais {len(ids) - 40}"
    posicao = next((i for i, campo in enumerate(embed.fields) if campo.name == nome), None)
    if posicao is None:
        embed.add_field(name=nome, value=texto, inline=False)
    else:
        embed.set_field_at(posicao, name=nome, value=texto, inline=False)


class Corrigir(ui.View):
    """Formulário com erro fecha. Este botão abre ele de novo, com o que a pessoa já tinha escrito.

    refazer: função que devolve o formulário já preenchido.
    """
    def __init__(self, refazer):
        super().__init__(timeout=900)
        self.refazer = refazer

    @ui.button(label="Corrigir", style=discord.ButtonStyle.success)
    async def corrigir(self, interacao, botao):
        await interacao.response.send_modal(self.refazer())


# ---------------------------------------------------------------- relógios
ULTIMO_ERRO = {}


@contextlib.contextmanager
def sem_parar(o_que):
    """Um erro no meio de um relógio (tasks.loop) desligaria ele de vez. Aqui vira uma linha no registro, uma vez
    só enquanto for o mesmo erro, e a próxima volta tenta de novo."""
    try:
        yield
    except Exception as erro:
        if ULTIMO_ERRO.get(o_que) != repr(erro):
            log.error("Erro com %s. Sigo tentando.", o_que, exc_info=erro)
        ULTIMO_ERRO[o_que] = repr(erro)
    else:
        ULTIMO_ERRO.pop(o_que, None)
