"""Do zero ao servidor montado, com o bot ligado. No Windows, é só abrir o onryu.bat.

Só para no que tem que ser você: colar o token, criar o servidor e autorizar o bot.
Fechou no meio? Abre de novo, que ele continua de onde parou. Com tudo pronto, só liga o bot.
"""
import asyncio
import contextlib
import datetime
import os
import webbrowser
from getpass import getpass

import discord
from dotenv import load_dotenv, set_key

import bot
import montar
from montar import PASTA, Parar

ENV = PASTA / ".env"
# O subir.py cria este arquivo quando o bot passa a rodar na Discloud. Aí aqui só se atualiza o servidor.
HOSPEDADO = PASTA / "hospedado.txt"
PORTAL = "https://discord.com/developers/applications"


def abrir(endereco):
    webbrowser.open(endereco)
    print(f"   Se o navegador não abrir, copia este endereço:\n   {endereco}\n")


# ---------------------------------------------------------------- 1. o bot
async def token_serve(token):
    async with discord.Client(intents=discord.Intents.none()) as cliente:
        try:
            await cliente.login(token)
        except discord.LoginFailure:
            return False
    return True


async def conseguir_token():
    """Usa o token do .env. Se não tiver, pede um e guarda lá."""
    load_dotenv(ENV)
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if token and await token_serve(token):
        return token
    if token:
        print("\nO token que tava no .env não vale mais.")
    print("\n1. O bot\n"
          "   Tô abrindo o portal do Discord. Lá:\n"
          "   - clica em New Application, põe o nome (Onryu, por exemplo) e cria;\n"
          "   - na aba Bot, clica em Reset Token e copia o token.")
    abrir(PORTAL)
    while True:
        # Juntar os pedaços tira espaço e quebra de linha que vêm na cópia.
        token = "".join(getpass("   Cola o token aqui e dá Enter (ele não aparece na tela): ").split())
        if token and await token_serve(token):
            break
        print("   O Discord recusou. Confere se é o token da aba Bot e cola de novo.")
    if not ENV.exists():
        ENV.write_text((PASTA / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
    set_key(ENV, "DISCORD_TOKEN", token, quote_mode="never")
    os.environ["DISCORD_TOKEN"] = token
    print("   Token certo. Guardei no .env, só no teu PC.")
    return token


def ve_quem_entra(app):
    return app.flags.gateway_guild_members or app.flags.gateway_guild_members_limited


async def preparar_bot(cliente):
    """Liga o Server Members Intent (sem ele o bot não vê quem entra) e põe a foto do clã."""
    app = await cliente.application_info()
    if not ve_quem_entra(app):
        flags = app.flags
        flags.gateway_guild_members_limited = True
        with contextlib.suppress(discord.HTTPException):
            app = await app.edit(flags=flags)
    while not ve_quem_entra(app):
        print("\n   Falta ligar um botão. Na página que tá abrindo, liga o Server Members Intent e salva.")
        abrir(f"{PORTAL}/{app.id}/bot")
        input("   Ligou? Dá Enter. ")
        app = await cliente.application_info()
    # Foto, capa e descrição do bot. É só enfeite: se o Discord recusar ou pedir pausa, segue.
    perfil = await cliente.fetch_user(cliente.user.id)
    novo = {}
    if perfil.avatar is None:
        novo["avatar"] = (PASTA / "imagens" / "icone.png").read_bytes()
    if perfil.banner is None:
        novo["banner"] = (PASTA / "imagens" / "perfil.png").read_bytes()
    with contextlib.suppress(discord.HTTPException, discord.RateLimited):
        if novo:
            await cliente.user.edit(**novo)
        if not app.description:
            await app.edit(description="O olho do Onryu Brasil. Recebe novato, cuida das fichas e faz a carteirinha.")


# ---------------------------------------------------------------- 2. o servidor
async def achar_servidor(cliente):
    servidores = [s async for s in cliente.fetch_guilds()]
    if not servidores:
        print("\n2. O servidor\n"
              "   No Discord, clica no + da lista de servidores, escolhe Criar o meu e põe o nome.")
        input("   Criou? Dá Enter, que eu abro a página de colocar o bot nele. ")
        abrir(montar.link_do_convite(cliente))
        print("   Lá, escolhe o servidor novo e autoriza tudo. Tô esperando aqui...")
        while not servidores:
            await asyncio.sleep(3)
            servidores = [s async for s in cliente.fetch_guilds()]
        print(f"   Achei: {servidores[0].name}")
    if len(servidores) > 1 and not os.getenv("SERVIDOR_ID", "").strip():
        print("\nO bot tá em mais de um servidor:")
        for i, servidor in enumerate(servidores, 1):
            print(f"   {i}. {servidor.name}")
        escolha = input("   Em qual eu monto? Digita o número: ").strip()
        if not escolha.isdigit() or not 1 <= int(escolha) <= len(servidores):
            raise Parar("Não entendi o número. Abre de novo.")
        os.environ["SERVIDOR_ID"] = str(servidores[int(escolha) - 1].id)
    return await montar.escolher_servidor(cliente)


async def canais_de_fabrica(servidor):
    """Os canais que o Discord põe sozinho em servidor novo, desde que ninguém tenha usado."""
    canais = await servidor.fetch_channels()
    idade = discord.utils.utcnow() - servidor.created_at
    if montar.REGISTRO.exists() or idade > datetime.timedelta(days=1) or len(canais) > 4:
        return []
    for canal in canais:
        if isinstance(canal, discord.TextChannel):
            async for mensagem in canal.history(limit=20):
                if not mensagem.is_system():  # "fulano entrou" é aviso do Discord, não conta
                    return []
    return canais


# ---------------------------------------------------------------- 3. a montagem
async def montar_servidor(cliente, servidor):
    """Cria o que falta. Devolve True se tem visual novo, que entra com o bot já ligado."""
    fabrica = await canais_de_fabrica(servidor)
    plano = await montar.fazer_plano(cliente, servidor, ignorar=fabrica)
    if not montar.tem_novidade(plano):
        print(f"\n{servidor.name} já tá montado e com o visual em dia.")
        return False
    primeira = not montar.REGISTRO.exists()
    print("\n3. A montagem" if primeira else "\nTem novidade pro servidor")
    montar.mostrar_plano(servidor, plano)
    if fabrica:
        print("- apaga os canais que o Discord criou sozinho: " + ", ".join(c.name for c in fabrica))
    while True:
        try:
            await montar.conferir_permissoes(cliente, servidor)
            break
        except Parar as erro:
            print("\n   " + str(erro).splitlines()[0])
            abrir(montar.link_do_convite(cliente))
            print("   Escolhe o mesmo servidor e autoriza com tudo marcado. Se não mudar nada, liga essa\n"
                  "   permissão no cargo do bot, em Configurações do servidor > Cargos.")
            input("   Pronto? Dá Enter. ")
            servidor = await cliente.fetch_guild(servidor.id)
    if input(f"\nDigita SIM pra aplicar em {servidor.name}: ").strip().upper() != "SIM":
        if primeira:
            raise Parar("Nada mudou no servidor. Abre de novo quando quiser.")
        print("Beleza, o servidor fica como tá.")
        return False
    for canal in fabrica:
        await canal.delete(reason=montar.MOTIVO)
    await montar.criar(cliente, servidor, plano, trocar_icone=servidor.icon is None)
    if primeira:
        print("\nServidor montado. Quem já é do clã precisa do cargo Lutador, "
              "senão não vê #ação, #caixa e os trios.")
    return montar.tem_visual(plano)


async def guiar():
    """Devolve True se sobrou visual pra aplicar com o bot ligado."""
    token = await conseguir_token()
    async with discord.Client(intents=discord.Intents.none(), max_ratelimit_timeout=60) as cliente:
        await cliente.login(token)
        await preparar_bot(cliente)
        servidor = await achar_servidor(cliente)
        falta_vestir = await montar_servidor(cliente, servidor)
        if falta_vestir and HOSPEDADO.exists():
            await montar.vestir(cliente)
            print("Pronto, visual aplicado.")
        return falta_vestir


def main():
    with montar.erros_explicados():
        vestir = asyncio.run(guiar())
    if HOSPEDADO.exists():
        print("\nO bot roda na Discloud, então aqui não precisa ligar. Pode fechar esta janela.")
        return
    print("\nLigando o bot. Deixa esta janela aberta: se ela fechar, ele desliga.")
    bot.main(vestir)


if __name__ == "__main__":
    main()
