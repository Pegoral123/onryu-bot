"""Monta o Discord do Onryu Brasil a partir do estrutura.py.

    python montar.py convite          link pra colocar o bot no servidor
    python montar.py                  mostra o que vai criar, sem mexer em nada
    python montar.py aplicar          cria o que falta (pede confirmação)
    python montar.py aplicar --icone  faz o mesmo e troca o ícone do servidor
    python montar.py desfazer         apaga só o que este script criou

Nunca apaga, renomeia ou move nada que já existia no servidor.
"""
import argparse
import asyncio
import contextlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import aiohttp
import discord
from dotenv import load_dotenv

from estrutura import CANAIS, CARGOS, HIERARQUIA

PASTA = Path(__file__).parent
REGISTRO = PASTA / "montagem.json"
MOTIVO = "Montagem do Onryu Brasil"

# O que o bot precisa pra montar. O Discord só deixa um bot dar a um cargo
# as permissões que ele mesmo tem, por isso as dos cargos entram junto.
PERMISSOES_DO_BOT = {
    "view_channel", "send_messages", "read_message_history", "attach_files",
    "embed_links", "connect", "create_public_threads", "create_private_threads",
    "manage_channels", "manage_roles", "manage_guild", "pin_messages",
    "mention_everyone", "manage_nicknames",
}.union(*(cargo.get("permissoes", []) for cargo in CARGOS))


class Parar(Exception):
    """Erro que o usuário resolve: vira uma mensagem, não um traceback."""


# ---------------------------------------------------------------- utilidades
def chave(nome):
    """'💬・Ação' e 'acao' viram a mesma chave, pra não duplicar canal."""
    sem_acento = unicodedata.normalize("NFKD", nome.lower())
    return "".join(c for c in sem_acento if c.isalnum())


def permissoes(nomes):
    return discord.Permissions(**{nome: True for nome in nomes})


def de_cargo_pra_cima(nome):
    return HIERARQUIA[: HIERARQUIA.index(nome) + 1]


def sobrescritas(canal, cargos, todos, bot):
    """Traduz 've' e 'escreve' do estrutura.py pras permissões do canal."""
    regras = {todos: {}, bot: {"view_channel": True}}
    voz = canal.get("voz", False)

    if canal["ve"] != "todos":
        regras[todos].update(view_channel=False)
        if voz:
            regras[todos].update(connect=False)
        for nome in de_cargo_pra_cima(canal["ve"]):
            liberado = {"view_channel": True}
            if voz:
                liberado["connect"] = True
            regras.setdefault(cargos[nome], {}).update(liberado)

    if not voz:
        regras[bot].update(send_messages=True, attach_files=True, embed_links=True,
                           read_message_history=True, pin_messages=True)
        if canal["escreve"] != "todos":
            regras[todos].update(send_messages=False, create_public_threads=False,
                                 create_private_threads=False)
            for nome in de_cargo_pra_cima(canal["escreve"]):
                regras.setdefault(cargos[nome], {}).update(send_messages=True)
                if canal.get("marca_todos"):
                    regras[cargos[nome]].update(mention_everyone=True)

    if not regras[todos]:
        return {}  # canal aberto: valem as permissões normais do servidor
    return {alvo: discord.PermissionOverwrite(**p) for alvo, p in regras.items() if p}


def texto_do_canal(canal, ids):
    """Lê o texto e troca #caixa, #avisos etc. pelo link do canal de verdade."""
    texto = (PASTA / "textos" / canal["texto"]).read_text(encoding="utf-8").strip()
    for nome, canal_id in ids.items():
        texto = re.sub(rf"(?<![\w#])#{re.escape(nome)}(?!\w)", f"<#{canal_id}>", texto)
    if len(texto) > 2000:
        raise Parar(f"textos/{canal['texto']} tem {len(texto)} caracteres; o Discord aceita 2000.")
    return texto


# ---------------------------------------------------------------- registro
def ler_registro():
    if REGISTRO.exists():
        return json.loads(REGISTRO.read_text(encoding="utf-8"))
    return {"servidor": None, "canais": [], "cargos": []}


def anotar(registro, tipo, item):
    """Salva a cada criação: se cair no meio, o desfazer ainda funciona."""
    registro[tipo].append({"id": item.id, "nome": item.name})
    REGISTRO.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- servidor
async def escolher_servidor(cliente):
    servidores = [s async for s in cliente.fetch_guilds()]
    if not servidores:
        raise Parar("O bot não está em nenhum servidor. Roda 'python montar.py convite' e abre o link.")
    pedido = os.getenv("SERVIDOR_ID", "").strip()
    if pedido:
        servidores = [s for s in servidores if str(s.id) == pedido]
        if not servidores:
            raise Parar(f"O bot não está no servidor {pedido} (SERVIDOR_ID do .env).")
    if len(servidores) > 1:
        lista = "\n".join(f"  {s.id}  {s.name}" for s in servidores)
        raise Parar(f"O bot está em mais de um servidor. Põe o ID certo em SERVIDOR_ID no .env:\n{lista}")
    return await cliente.fetch_guild(servidores[0].id)


def link_do_convite(cliente):
    return discord.utils.oauth_url(cliente.application_id, permissions=permissoes(PERMISSOES_DO_BOT),
                                   scopes=("bot", "applications.commands"))


async def conferir_permissoes(cliente, servidor):
    eu = await servidor.fetch_member(cliente.user.id)
    faltam = [p for p in sorted(PERMISSOES_DO_BOT) if not getattr(eu.guild_permissions, p)]
    if faltam:
        raise Parar("Falta permissão pro bot: " + ", ".join(faltam)
                    + ".\nAbre de novo o link do 'python montar.py convite' e autoriza tudo.")


async def mandadas_pelo_bot(cliente, canal):
    return [m async for m in canal.history(limit=20) if m.author.id == cliente.user.id]


async def fazer_plano(cliente, servidor, ignorar=()):
    """Compara o estrutura.py com o que já existe."""
    existentes = [c for c in await servidor.fetch_channels() if c not in ignorar]
    cargos = {chave(r.name): r for r in servidor.roles if not r.managed}
    blocos = {chave(c.name): c for c in existentes if isinstance(c, discord.CategoryChannel)}
    textos = {chave(c.name): c for c in existentes if isinstance(c, discord.TextChannel)}
    vozes = {chave(c.name): c for c in existentes if isinstance(c, discord.VoiceChannel)}
    plano = {
        "cargos": [(c, cargos.get(chave(c["nome"]))) for c in CARGOS],
        "blocos": [(b, blocos.get(chave(b))) for b in dict.fromkeys(c["bloco"] for c in CANAIS)],
        "canais": [(c, (vozes if c.get("voz") else textos).get(chave(c["nome"]))) for c in CANAIS],
    }
    # Texto só vai em canal que este script criou, e só se ainda não foi.
    nossos = {c["id"] for c in ler_registro()["canais"]}
    plano["textos"] = []
    for canal, existe in plano["canais"]:
        if not canal.get("texto") or (existe and existe.id not in nossos):
            continue
        mandadas = await mandadas_pelo_bot(cliente, existe) if existe else []
        if not any(m.content for m in mandadas):
            plano["textos"].append((canal, not mandadas))
    usados = {c.id for _, c in plano["blocos"] + plano["canais"] if c}
    plano["outros"] = [c for c in existentes if c.id not in usados]
    return plano


def quanto_falta(plano):
    novos = [x for grupo in ("cargos", "blocos", "canais") for x, existe in plano[grupo] if not existe]
    return len(novos) + len(plano["textos"])


def mostrar_plano(servidor, plano):
    print(f"\nServidor: {servidor.name}\n")
    print("Cargos")
    for cargo, existe in plano["cargos"]:
        print(f"  {'=' if existe else '+'} {cargo['nome']}")
    for bloco, existe in plano["blocos"]:
        print(f"\n{'=' if existe else '+'} {bloco}")
        for canal, achado in plano["canais"]:
            if canal["bloco"] != bloco:
                continue
            nome = canal["nome"] if canal.get("voz") else "#" + canal["nome"]
            limite = f" (até {canal['limite']})" if canal.get("limite") else ""
            print(f"  {'=' if achado else '+'} {nome}{limite}")
    if plano["textos"]:
        print("\n+ texto em " + ", ".join("#" + c["nome"] for c, _ in plano["textos"]))
    print("\n+ vai criar    = já existe, fica como está")
    if plano["outros"]:
        print("Fora do plano, não mexo: " + ", ".join(c.name for c in plano["outros"]))


async def aplicar(cliente, servidor, plano, trocar_icone):
    registro = ler_registro()
    if registro["servidor"] not in (None, servidor.id):
        raise Parar("O montagem.json é de outro servidor. Renomeia ele antes de montar neste.")
    registro["servidor"] = servidor.id

    cargos = {}
    for cargo, existe in plano["cargos"]:
        if not existe:
            existe = await servidor.create_role(
                name=cargo["nome"], colour=discord.Colour(cargo.get("cor", 0)),
                permissions=permissoes(cargo.get("permissoes", [])),
                hoist=cargo.get("separado", False), mentionable=cargo.get("mencionavel", False),
                reason=MOTIVO)
            anotar(registro, "cargos", existe)
            print(f"  cargo {cargo['nome']}")
        cargos[cargo["nome"]] = existe

    blocos = {}
    for bloco, existe in plano["blocos"]:
        if not existe:
            existe = await servidor.create_category(bloco, reason=MOTIVO)
            anotar(registro, "canais", existe)
            print(f"  bloco {bloco}")
        blocos[bloco] = existe

    bot = servidor.self_role or discord.Object(cliente.user.id, type=discord.Member)
    textos = {}
    for canal, existe in plano["canais"]:
        if not existe:
            comum = dict(category=blocos[canal["bloco"]], reason=MOTIVO,
                         overwrites=sobrescritas(canal, cargos, servidor.default_role, bot))
            if canal.get("voz"):
                existe = await servidor.create_voice_channel(
                    canal["nome"], user_limit=canal.get("limite", 0), **comum)
            else:
                existe = await servidor.create_text_channel(
                    canal["nome"], topic=canal.get("topico"), **comum)
            anotar(registro, "canais", existe)
            print(f"  canal {canal['nome']}")
        if not canal.get("voz"):
            textos[canal["nome"]] = existe

    ids = {nome: canal.id for nome, canal in textos.items()}
    for canal, falta_imagem in plano["textos"]:
        destino = textos[canal["nome"]]
        conteudo = texto_do_canal(canal, ids)
        if canal.get("imagem") and falta_imagem:
            await destino.send(file=discord.File(PASTA / "imagens" / canal["imagem"]))
        mensagem = await destino.send(conteudo, allowed_mentions=discord.AllowedMentions.none())
        if canal.get("fixar"):
            await mensagem.pin(reason=MOTIVO)
        print(f"  texto em #{canal['nome']}")

    if trocar_icone:
        if servidor.icon:
            antigo = PASTA / "imagens" / "icone-antigo.png"
            if not antigo.exists():
                antigo.write_bytes(await servidor.icon.replace(format="png", size=1024).read())
                print("  ícone antigo salvo em imagens/icone-antigo.png")
        await servidor.edit(icon=(PASTA / "imagens" / "icone.png").read_bytes(), reason=MOTIVO)
        print("  ícone do servidor")


async def desfazer(cliente, servidor):
    registro = ler_registro()
    if registro["servidor"] != servidor.id:
        raise Parar("Não tem montagem deste servidor anotada no montagem.json.")
    print(f"\nVai apagar de {servidor.name}, com as mensagens que tiver dentro:")
    print("  canais: " + (", ".join(c["nome"] for c in registro["canais"]) or "nenhum"))
    print("  cargos: " + (", ".join(c["nome"] for c in registro["cargos"]) or "nenhum"))
    if input("\nDigita APAGAR pra confirmar: ").strip() != "APAGAR":
        print("Nada foi apagado.")
        return
    atuais = {c.id: c for c in await servidor.fetch_channels()}
    for item in reversed(registro["canais"]):
        if item["id"] in atuais:
            await atuais[item["id"]].delete(reason=MOTIVO)
    for item in registro["cargos"]:
        cargo = servidor.get_role(item["id"])
        if cargo:
            await cargo.delete(reason=MOTIVO)
    REGISTRO.unlink()
    print("Pronto, voltou como era antes. O ícone, se você trocou, é na mão.")


# ---------------------------------------------------------------- comandos
async def principal(args):
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise Parar("Falta o token. Copia o .env.example pra .env e cola o token do bot lá.")

    async with discord.Client(intents=discord.Intents.none()) as cliente:
        try:
            await cliente.login(token)
        except discord.LoginFailure:
            raise Parar("O Discord recusou o token. Gera outro no portal e atualiza o .env.")

        if args.comando == "convite":
            print("\nAbre este link com quem tem 'Gerenciar servidor':\n")
            print(link_do_convite(cliente))
            return

        servidor = await escolher_servidor(cliente)
        if args.comando == "desfazer":
            await desfazer(cliente, servidor)
            return

        plano = await fazer_plano(cliente, servidor)
        mostrar_plano(servidor, plano)
        await conferir_permissoes(cliente, servidor)
        if args.comando == "ver":
            print("\nIsso foi só a simulação. Pra criar: python montar.py aplicar")
            return
        if not quanto_falta(plano) and not args.icone:
            print("\nJá está tudo montado.")
            return
        if input(f"\nDigita SIM pra montar em {servidor.name}: ").strip().upper() != "SIM":
            print("Nada foi criado.")
            return
        await aplicar(cliente, servidor, plano, args.icone)
        print("\nMontado. Agora dá o cargo Lutador pra quem já é do clã, "
              "senão a pessoa não vê #ação, #caixa e os trios.")


@contextlib.contextmanager
def erros_explicados():
    """Troca o traceback por uma frase que dá pra resolver."""
    try:
        yield
    except Parar as erro:
        sys.exit(f"\n{erro}")
    except discord.Forbidden as erro:
        dica = ("O servidor exige 2FA: ativa a verificação em duas etapas na conta dona do bot."
                if erro.code == 60003 else
                "Confere se o cargo do bot está acima dos outros em Configurações > Cargos.")
        sys.exit(f"\nO Discord negou ({erro.code}): {erro.text}\n{dica}")
    except aiohttp.ClientConnectionError:
        sys.exit("\nNão consegui falar com o Discord. Confere a internet: rede de trabalho ou escola costuma bloquear.")
    except discord.HTTPException as erro:
        sys.exit(f"\nO Discord respondeu com erro ({erro.status}): {erro.text}")
    except KeyboardInterrupt:
        sys.exit("\nParei aqui.")


def main():
    load_dotenv(PASTA / ".env")
    parser = argparse.ArgumentParser(description="Monta o Discord do Onryu Brasil.")
    parser.add_argument("comando", nargs="?", default="ver",
                        choices=["ver", "convite", "aplicar", "desfazer"])
    parser.add_argument("--icone", action="store_true", help="troca também o ícone do servidor")
    with erros_explicados():
        asyncio.run(principal(parser.parse_args()))


if __name__ == "__main__":
    main()
