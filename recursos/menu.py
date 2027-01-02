"""Menu do clã: tudo que o bot faz, em botão. Fica fixado no #geral, e o /menu abre o mesmo só pra quem digitou.

O desenho dos botões tá no visual.py, e aqui cada um é ligado na função dele. "Registrar venda", "Minha ficha" e
"Mexer no saldo" não passam por aqui: são os mesmos botões do #caixa e do #apresentação.
"""
import discord
from discord import app_commands, ui
from discord.ext import commands

import visual
from recursos import avisos, bora, calls, ids, ranking, reuniao, sos, wipe
from recursos.comum import emojis_de


async def abrir(interacao):
    await interacao.response.send_message(view=visual.so_os_botoes("menu", emojis_de(interacao.guild)), ephemeral=True)


FAZ = {"abrir": abrir, "bora": bora.convidar, "sos": sos.pedir, "call": calls.abrir_pelo_menu, "editar": calls.editar,
       "ids": ids.mostrar, "ranking": ranking.mostrar, "avisos": avisos.escolher, "reuniao": reuniao.marcar,
       "wipe": wipe.marcar}


class BotaoDoMenu(ui.DynamicItem[ui.Button], template=r"onryu:menu:(?P<nome>[a-z]+)"):
    def __init__(self, item, nome):
        super().__init__(item)
        self.nome = nome

    @classmethod
    async def from_custom_id(cls, interacao, item, achado):
        return cls(item, achado["nome"])

    async def callback(self, interacao):
        await FAZ[self.nome](interacao)


class Menu(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_dynamic_items(BotaoDoMenu)

    @app_commands.command(description="Tudo que o bot faz, em botão")
    async def menu(self, interacao: discord.Interaction):
        await abrir(interacao)


async def setup(bot):
    await bot.add_cog(Menu(bot))
