"""O bot do clã. É um bot só, com um arquivo por função dentro de recursos/.

    python bot.py

Deixa a janela aberta: ele só responde enquanto estiver rodando. Ctrl+C desliga.
"""
import contextlib
import ctypes
import logging
import os
import sys
import time
from datetime import datetime

import aiohttp
import discord
from discord.ext import commands
from dotenv import load_dotenv

import montar
from montar import PASTA
from recursos.comum import BRASILIA

# Função nova: cria o arquivo em recursos/ e põe o nome aqui.
# A ordem importa: quem usa outro vem depois dele, senão o Python carrega o mesmo arquivo duas vezes.
RECURSOS = ["recursos.apresentacao", "recursos.calls", "recursos.ids", "recursos.ranking", "recursos.caixa",
            "recursos.atualizacoes", "recursos.placar", "recursos.bora", "recursos.sos", "recursos.reuniao",
            "recursos.menu"]

log = logging.getLogger("onryu")


class BotDoCla(commands.Bot):
    def __init__(self, vestir=False):
        super().__init__(
            command_prefix=commands.when_mentioned,
            help_command=None,
            intents=discord.Intents(guilds=True, members=True, expressions=True, voice_states=True),
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            activity=discord.CustomActivity(name="De olho em quem entra"),
        )
        self.falta_vestir = vestir
        self.ja_ligou = False

    async def setup_hook(self):
        for recurso in RECURSOS:
            await self.load_extension(recurso)

    async def on_ready(self):
        if self.ja_ligou:  # a internet caiu e voltou
            return
        self.ja_ligou = True
        print(f"{datetime.now(BRASILIA):%d/%m %H:%M:%S} {self.user.name} ligado em: "
              + ", ".join(s.name for s in self.guilds))
        if self.falta_vestir:
            await self.vestir()
        self.dispatch("servidor_pronto")  # os recursos que mexem em página esperam este aviso
        await self.registrar_comandos()

    async def registrar_comandos(self):
        """Os comandos com barra. Registrados no servidor, eles aparecem na hora."""
        for servidor in self.guilds:
            self.tree.copy_global_to(guild=servidor)
            try:
                await self.tree.sync(guild=servidor)
            except discord.HTTPException as erro:
                print(f"Os comandos com barra não entraram em {servidor.name} ({erro}). O resto do bot funciona.")

    async def vestir(self):
        """Aplica o visual sem parar de atender. Se der errado, o bot continua ligado."""
        print("Já dá pra usar o bot. O visual vai entrando aos poucos, porque o Discord limita o ritmo.")
        try:
            await montar.vestir(self)
        except Exception as erro:
            frase = montar.explicar(erro)
            if frase is None:
                log.exception("Erro no visual")
            print(f"\nO visual parou no meio. {frase or ''}\n"
                  "O bot continua ligado. Pra terminar o resto, fecha e abre o onryu.bat.")
        else:
            print("Pronto, visual aplicado.")


def devolver_memoria():
    """Faz a memória de cada imagem voltar pro sistema assim que ela é solta. Hospedagem grátis dá 100 MB."""
    if sys.platform == "linux":
        with contextlib.suppress(AttributeError, OSError):  # nem todo Linux tem esse ajuste
            ctypes.CDLL(None).mallopt(-3, 128 * 1024)  # M_MMAP_THRESHOLD


def main(vestir=False):
    devolver_memoria()
    sys.stdout.reconfigure(line_buffering=True)  # senão o registro da hospedagem mostra os prints atrasados
    load_dotenv(PASTA / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("Falta o token. Copia o .env.example pra .env e cola o token do bot lá.")
    discord.utils.setup_logging(level=logging.WARNING, root=False)
    while True:
        try:
            return BotDoCla(vestir).run(token, log_handler=None)
        except discord.LoginFailure:
            sys.exit("O Discord recusou o token. Gera outro no portal e atualiza o .env.")
        except discord.PrivilegedIntentsRequired:
            sys.exit("Falta ligar o 'Server Members Intent': portal do Discord > seu bot > aba Bot > "
                     "Privileged Gateway Intents. Sem isso o bot não vê quem entra.")
        except (aiohttp.ClientConnectionError, discord.DiscordServerError):
            # Numa hospedagem grátis ninguém liga o bot de novo, então ele mesmo insiste.
            print("Não consegui falar com o Discord. Confere a internet. Tento de novo em 30 segundos.")
            time.sleep(30)


if __name__ == "__main__":
    main()
