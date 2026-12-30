"""O que mais de um recurso usa: achar canal e cargo pelo nome, saber quem é da liderança, ler botão de mensagem."""
import re
from datetime import timedelta, timezone

import discord
from discord import ui

from montar import chave

LIDERANCA = ("Oficial", "Líder")
BRASILIA = timezone(timedelta(hours=-3))  # hospedagem costuma rodar em outro fuso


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


def botoes(componentes):
    """Os custom_id de todos os botões, mesmo dentro de caixa."""
    for item in componentes:
        if getattr(item, "custom_id", None):
            yield item.custom_id
        yield from botoes(getattr(item, "children", []))


def tem_botao(mensagem, custom_id):
    return custom_id in botoes(mensagem.components)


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
