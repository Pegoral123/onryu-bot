"""O bot do clã. É um bot só, com um arquivo por função dentro de recursos/.

    python bot.py

Deixa a janela aberta: ele só responde enquanto estiver rodando. Ctrl+C desliga.
"""
import logging
import os
import sys

import aiohttp
import discord
from discord.ext import commands
from dotenv import load_dotenv

from montar import PASTA

# Função nova: cria o arquivo em recursos/ e põe o nome aqui.
RECURSOS = ["recursos.apresentacao"]


class BotDoCla(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=commands.when_mentioned,
            help_command=None,
            intents=discord.Intents(guilds=True, members=True, expressions=True),
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            activity=discord.CustomActivity(name="De olho em quem entra"),
        )

    async def setup_hook(self):
        for recurso in RECURSOS:
            await self.load_extension(recurso)

    async def on_ready(self):
        print(f"{self.user.name} ligado em: " + ", ".join(s.name for s in self.guilds))


def main():
    load_dotenv(PASTA / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("Falta o token. Copia o .env.example pra .env e cola o token do bot lá.")
    try:
        BotDoCla().run(token, log_level=logging.WARNING)
    except discord.LoginFailure:
        sys.exit("O Discord recusou o token. Gera outro no portal e atualiza o .env.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Falta ligar o 'Server Members Intent': portal do Discord > seu bot > aba Bot > "
                 "Privileged Gateway Intents. Sem isso o bot não vê quem entra.")
    except aiohttp.ClientConnectionError:
        sys.exit("Não consegui falar com o Discord. Confere a internet.")


if __name__ == "__main__":
    main()
