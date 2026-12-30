"""Monta o Discord do Onryu Brasil a partir do estrutura.py.

    python montar.py convite          link pra colocar o bot no servidor
    python montar.py                  mostra o que vai criar, sem mexer em nada
    python montar.py aplicar          cria o que falta (pede confirmação)
    python montar.py aplicar --icone  faz o mesmo e troca o ícone do servidor
    python montar.py desfazer         apaga só o que este script criou

Também cuida do visual: ícone no nome, cor dos cargos, emojis e a página de abertura dos canais.
Só mexe no que ele mesmo criou, e só quando mudou algo no estrutura.py, em textos/ ou em imagens/.
Se você trocar um nome ou uma cor pelo Discord, ele não desfaz.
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

import visual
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
    "mention_everyone", "manage_nicknames", "create_expressions",
}.union(*(cargo.get("permissoes", []) for cargo in CARGOS))


EM_PORTUGUES = {"create_expressions": "Criar expressões (os emojis do clã)", "manage_nicknames": "Gerenciar apelidos"}


class Parar(Exception):
    """Erro que o usuário resolve: vira uma mensagem, não um traceback."""


# ---------------------------------------------------------------- utilidades
def chave(nome):
    """'💬・Ação' e 'acao' viram a mesma chave, pra não duplicar canal."""
    sem_acento = unicodedata.normalize("NFKD", nome.lower())
    return "".join(c for c in sem_acento if c.isalnum())


def nome_no_discord(canal):
    return f"{canal['icone']}・{canal['nome']}" if canal.get("icone") else canal["nome"]


def nome_do_bloco(bloco):
    return f"◢ {bloco.upper()}"


def achar_placar(vozes, nome):
    """O canal do placar, que muda de nome sozinho: "Saldo: 120.000". Vale o mais antigo, porque alguém pode
    dar esse nome pra uma call."""
    return min((c for c in vozes if chave(c.name).startswith(chave(nome))), key=lambda c: c.id, default=None)


def botoes(componentes):
    """Os custom_id de todos os botões, mesmo dentro de caixa."""
    for item in componentes:
        if getattr(item, "custom_id", None):
            yield item.custom_id
        yield from botoes(getattr(item, "children", []))


def permissoes(nomes):
    return discord.Permissions(**{nome: True for nome in nomes})


def de_cargo_pra_cima(nome):
    return HIERARQUIA[: HIERARQUIA.index(nome) + 1]


def sobrescritas(canal, cargos, todos, bot):
    """Traduz 've' e 'escreve' do estrutura.py pras permissões do canal."""
    regras = {todos: {}, bot: {"view_channel": True}}
    voz, travado = canal.get("voz", False), canal.get("travado", False)

    if canal["ve"] != "todos":
        regras[todos].update(view_channel=False)
        for nome in de_cargo_pra_cima(canal["ve"]):
            liberado = {"view_channel": True}
            if voz and not travado:
                liberado["connect"] = True
            regras.setdefault(cargos[nome], {}).update(liberado)
    if voz and (travado or canal["ve"] != "todos"):
        regras[todos].update(connect=False)
        regras[bot].update(connect=True)  # sem isso ele não consegue mover ninguém de lá, nem trocar o nome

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


def nivel(canal):
    """0 é só o Líder; quanto maior, mais gente vê."""
    return len(HIERARQUIA) if canal["ve"] == "todos" else HIERARQUIA.index(canal["ve"])


def texto_do_canal(canal, ids):
    """Lê o texto e troca #avisos pelo link do canal de verdade.

    Se quem lê pode não enxergar o outro canal, fica o nome escrito: o link apareceria como "sem acesso".
    """
    texto = (PASTA / "textos" / canal["texto"]).read_text(encoding="utf-8").strip()
    for outro in CANAIS:
        if outro["nome"] in ids and nivel(outro) >= nivel(canal):
            texto = re.sub(rf"(?<![\w#])#{re.escape(outro['nome'])}(?!\w)", f"<#{ids[outro['nome']]}>", texto)
    if len(texto) > 3900:
        raise Parar(f"textos/{canal['texto']} tem {len(texto)} caracteres; cabe até 3900.")
    return texto


# ---------------------------------------------------------------- registro
def ler_registro():
    registro = {"servidor": None, "canais": [], "cargos": [], "feito": {}}
    if REGISTRO.exists():
        registro.update(json.loads(REGISTRO.read_text(encoding="utf-8")))
    return registro


def salvar(registro):
    REGISTRO.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")


def anotar(registro, tipo, item):
    """Salva a cada criação: se cair no meio, o desfazer ainda funciona."""
    registro[tipo].append({"id": item.id, "nome": item.name})
    salvar(registro)


def marcar(registro, nome, valor):
    """Guarda o que já foi aplicado, pra não refazer nem brigar com quem mudou pelo Discord."""
    registro["feito"][nome] = valor
    salvar(registro)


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
        raise Parar("Falta permissão pro bot: " + ", ".join(EM_PORTUGUES.get(p, p) for p in faltam)
                    + ".\nAbre de novo o link do 'python montar.py convite' e autoriza tudo.")


async def fazer_plano(cliente, servidor, ignorar=()):
    """Compara o estrutura.py com o que já existe."""
    existentes = [c for c in await servidor.fetch_channels() if c not in ignorar]
    registro = ler_registro()
    criados = {x["id"]: chave(x["nome"]) for x in registro["canais"] + registro["cargos"]}

    def por_nome(itens):
        """O que o script criou é achado mesmo que tenham trocado o nome pelo Discord."""
        return {chave(x.name): x for x in itens} | {criados[x.id]: x for x in itens if x.id in criados}

    cargos = por_nome([r for r in servidor.roles if not r.managed])
    blocos = por_nome([c for c in existentes if isinstance(c, discord.CategoryChannel)])
    textos = por_nome([c for c in existentes if isinstance(c, discord.TextChannel)])
    todas = [c for c in existentes if isinstance(c, discord.VoiceChannel)]
    vozes = por_nome(todas)
    for canal in CANAIS:
        if canal.get("travado"):
            vozes.setdefault(chave(canal["nome"]), achar_placar(todas, canal["nome"]))
    plano = {
        "cargos": [(c, cargos.get(chave(c["nome"]))) for c in CARGOS],
        "blocos": [(b, blocos.get(chave(b))) for b in dict.fromkeys(c["bloco"] for c in CANAIS if c["bloco"])],
        "canais": [(c, (vozes if c.get("voz") else textos).get(chave(c["nome"]))) for c in CANAIS],
    }
    # O visual só mexe no que este script criou, e só no que mudou desde a última vez.
    feito, nossos = registro["feito"], criados
    nomes = ([(existe, nome_do_bloco(b)) for b, existe in plano["blocos"]]
             + [(existe, nome_no_discord(c)) for c, existe in plano["canais"]])
    plano["nomes"] = [(x, nome) for x, nome in nomes
                      if x and x.id in nossos and feito.get(f"nome:{x.id}") != nome]
    plano["cores"] = [(x, c["cor"]) for c, x in plano["cargos"]
                      if x and x.id in nossos and c.get("cor") and feito.get(f"cor:{x.id}") != c["cor"]]
    ja_tem = {e.name for e in await servidor.fetch_emojis()}
    plano["emojis"] = [a for a in sorted((PASTA / "imagens" / "emojis").glob("*.png"))
                       if a.stem not in ja_tem and f"emoji:{a.stem}" not in feito]
    plano["paginas"] = [c for c, existe in plano["canais"]
                        if c.get("faixa") and (not existe or existe.id in nossos)
                        and (feito.get(f"pagina:{c['nome']}", {}).get("versao") != visual.versao(c)
                             or existe and not await tem_mensagem(existe, feito[f"pagina:{c['nome']}"]["id"]))]
    usados = {c.id for _, c in plano["blocos"] + plano["canais"] if c}
    plano["outros"] = [c for c in existentes if c.id not in usados]
    return plano


async def tem_mensagem(canal, numero):
    try:
        await canal.fetch_message(numero)
    except discord.NotFound:  # alguém apagou
        return False
    return True


def falta_criar(plano):
    return any(not existe for grupo in ("cargos", "blocos", "canais") for _, existe in plano[grupo])


def tem_visual(plano):
    return any(plano[x] for x in ("nomes", "cores", "emojis", "paginas"))


def tem_novidade(plano):
    return falta_criar(plano) or tem_visual(plano)


def mostrar_plano(servidor, plano):
    print(f"\nServidor: {servidor.name}")
    if falta_criar(plano):
        print("\nCargos")
        for cargo, existe in plano["cargos"]:
            print(f"  {'=' if existe else '+'} {cargo['nome']}")
        for bloco, existe in [(None, True), *plano["blocos"]]:
            print(f"\n{'=' if existe else '+'} {bloco or 'Topo da lista'}")
            for canal, achado in plano["canais"]:
                if canal["bloco"] != bloco:
                    continue
                nome = canal["nome"] if canal.get("voz") else "#" + canal["nome"]
                limite = f" (até {canal['limite']})" if canal.get("limite") else ""
                print(f"  {'=' if achado else '+'} {nome}{limite}")
        print("\n+ vai criar    = já existe, fica como está")
    visuais = [
        (plano["nomes"], "ícone no nome de {} canais e blocos"),
        (plano["cores"], "cor em {} cargos"),
        (plano["emojis"], "{} emojis do clã"),
        (plano["paginas"], "página de abertura em " + ", ".join("#" + c["nome"] for c in plano["paginas"])),
    ]
    if any(itens for itens, _ in visuais):
        print("\nVisual")
        for itens, frase in visuais:
            if itens:
                print("  * " + frase.format(len(itens)))
    if plano["outros"]:
        print("\nFora do plano, não mexo: " + ", ".join(c.name for c in plano["outros"]))


async def criar(cliente, servidor, plano, trocar_icone):
    """Cargos, blocos, canais e ícone: o que o bot precisa pra funcionar. É rápido."""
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
            marcar(registro, f"cor:{existe.id}", cargo.get("cor", 0))
            print(f"  cargo {cargo['nome']}")
        cargos[cargo["nome"]] = existe

    blocos = {}
    for bloco, existe in plano["blocos"]:
        if not existe:
            existe = await servidor.create_category(nome_do_bloco(bloco), reason=MOTIVO)
            anotar(registro, "canais", existe)
            marcar(registro, f"nome:{existe.id}", nome_do_bloco(bloco))
            print(f"  bloco {bloco}")
        blocos[bloco] = existe

    bot = servidor.self_role or discord.Object(cliente.user.id, type=discord.Member)
    for canal, existe in plano["canais"]:
        if not existe:
            comum = dict(category=blocos.get(canal["bloco"]), reason=MOTIVO,
                         overwrites=sobrescritas(canal, cargos, servidor.default_role, bot))
            if canal.get("voz"):
                existe = await servidor.create_voice_channel(
                    nome_no_discord(canal), user_limit=canal.get("limite", 0), **comum)
            else:
                existe = await servidor.create_text_channel(
                    nome_no_discord(canal), topic=canal.get("topico"), **comum)
            anotar(registro, "canais", existe)
            marcar(registro, f"nome:{existe.id}", nome_no_discord(canal))
            print(f"  canal {canal['nome']}")

    if trocar_icone:
        if servidor.icon:
            antigo = PASTA / "imagens" / "icone-antigo.png"
            if not antigo.exists():
                antigo.write_bytes(await servidor.icon.replace(format="png", size=1024).read())
                print("  ícone antigo salvo em imagens/icone-antigo.png")
        await servidor.edit(icon=(PASTA / "imagens" / "icone.png").read_bytes(), reason=MOTIVO)
        print("  ícone do servidor")


async def vestir(cliente):
    """Nomes, páginas, emojis e cores do servidor já montado.

    Pode levar minutos, porque o Discord limita o ritmo. Por isso o onryu.bat faz isso com o bot já
    ligado, e o que mais aparece vai antes: cor de cargo é o mais demorado e fica pro fim.
    """
    servidor = await escolher_servidor(cliente)
    plano = await fazer_plano(cliente, servidor)
    registro = ler_registro()
    for canal, nome in plano["nomes"]:
        await canal.edit(name=nome, reason=MOTIVO)
        marcar(registro, f"nome:{canal.id}", nome)
        print(f"  nome {nome}")

    # Os emojis que as páginas usam vão antes delas.
    usados = {"onryu_sim", "onryu_nao"}.union(
        emoji for pagina in visual.BOTOES.values() for linha in pagina.values() for _, _, emoji, _ in linha)
    await criar_emojis(servidor, registro, [a for a in plano["emojis"] if a.stem in usados])
    emojis = {e.name: e for e in await servidor.fetch_emojis()}
    textos = {c["nome"]: canal for c, canal in plano["canais"] if canal and not c.get("voz")}
    ids = {nome: canal.id for nome, canal in textos.items()}
    for canal in plano["paginas"]:
        if canal["nome"] not in textos:  # canal que ainda não foi criado
            continue
        await publicar_pagina(cliente, servidor, registro, canal, textos[canal["nome"]], ids, emojis)
        print(f"  página de #{canal['nome']}")
    await criar_emojis(servidor, registro, [a for a in plano["emojis"] if a.stem not in usados])

    for cargo, cor in plano["cores"]:
        await cargo.edit(colour=discord.Colour(cor), reason=MOTIVO)
        marcar(registro, f"cor:{cargo.id}", cor)
        print(f"  cor do cargo {cargo.name}")


async def criar_emojis(servidor, registro, arquivos):
    for arquivo in arquivos:
        emoji = await servidor.create_custom_emoji(name=arquivo.stem, image=arquivo.read_bytes(), reason=MOTIVO)
        marcar(registro, f"emoji:{arquivo.stem}", emoji.id)
        print(f"  emoji :{arquivo.stem}:")


async def publicar_pagina(cliente, servidor, registro, canal, destino, ids, emojis):
    """Atualiza a página do canal; se ainda não tem, manda, fixa e tira o que ela substitui."""
    link_da_ficha = f"https://discord.com/channels/{servidor.id}/{ids['apresentação']}"
    try:
        pagina = visual.montar_pagina(canal, texto_do_canal(canal, ids), emojis, link_da_ficha)
    except ValueError:  # o Discord aceita até 40 peças por mensagem
        raise Parar(f"A página de #{canal['nome']} ficou grande demais. Nas regras cabem até 10.")
    arquivos = [discord.File(a) for a in visual.arquivos_da_pagina(canal)]
    mensagem, anterior = None, registro["feito"].get(f"pagina:{canal['nome']}")
    if anterior:
        with contextlib.suppress(discord.NotFound):  # alguém apagou: manda de novo
            mensagem = await destino.fetch_message(anterior["id"])
    if mensagem:
        await mensagem.edit(view=pagina, attachments=arquivos)
    else:
        mensagem = await destino.send(view=pagina, files=arquivos, allowed_mentions=discord.AllowedMentions.none())
        # Ainda sem a versão: se cair antes de fixar, na próxima vez ele termina esta em vez de mandar outra.
        marcar(registro, f"pagina:{canal['nome']}", {"id": mensagem.id, "versao": None})
    if canal.get("fixar") and not mensagem.pinned:
        await mensagem.pin(reason=MOTIVO)
    # Sai o que ela substitui: texto solto de versão antiga, outra cópia dela e o aviso de "fixou uma mensagem".
    # O que alguém fixou por conta própria, como um ranking, fica.
    meus = set(botoes(pagina.children))
    async for velha in destino.history(limit=50):
        solta = not (velha.components or velha.embeds or velha.attachments)
        copia = meus.intersection(botoes(velha.components))
        substituida = (canal["nome"] == "regras" or velha.type is discord.MessageType.pins_add
                       or velha.pinned and (solta or copia))
        if velha.author.id == cliente.user.id and velha.id != mensagem.id and substituida:
            await velha.delete()
    marcar(registro, f"pagina:{canal['nome']}", {"id": mensagem.id, "versao": visual.versao(canal)})


async def desfazer(cliente, servidor):
    registro = ler_registro()
    if registro["servidor"] != servidor.id:
        raise Parar("Não tem montagem deste servidor anotada no montagem.json.")
    print(f"\nVai apagar de {servidor.name}, com as mensagens que tiver dentro:")
    print("  canais: " + (", ".join(c["nome"] for c in registro["canais"]) or "nenhum"))
    print("  cargos: " + (", ".join(c["nome"] for c in registro["cargos"]) or "nenhum"))
    emojis = {valor for nome, valor in registro["feito"].items() if nome.startswith("emoji:")}
    print(f"  emojis do clã: {len(emojis)}")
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
    for emoji in await servidor.fetch_emojis():
        if emoji.id in emojis:
            await emoji.delete(reason=MOTIVO)
    REGISTRO.unlink()
    print("Pronto, voltou como era antes. O ícone, se você trocou, é na mão.")


# ---------------------------------------------------------------- comandos
async def principal(args):
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise Parar("Falta o token. Copia o .env.example pra .env e cola o token do bot lá.")

    async with discord.Client(intents=discord.Intents.none(), max_ratelimit_timeout=60) as cliente:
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
        if not tem_novidade(plano) and not args.icone:
            print("\nJá está tudo montado.")
            return
        if input(f"\nDigita SIM pra montar em {servidor.name}: ").strip().upper() != "SIM":
            print("Nada foi criado.")
            return
        await criar(cliente, servidor, plano, args.icone)
        await vestir(cliente)
        print("\nMontado. Agora dá o cargo Lutador pra quem já é do clã, "
              "senão a pessoa não vê #ação, #caixa e os trios.")


def explicar(erro):
    """O erro numa frase que dá pra resolver, ou None se for um que ninguém previu."""
    if isinstance(erro, Parar):
        return str(erro)
    if isinstance(erro, discord.Forbidden):
        dica = ("O servidor exige 2FA: ativa a verificação em duas etapas na conta dona do bot."
                if erro.code == 60003 else
                "Confere se o cargo do bot está acima dos outros em Configurações > Cargos.")
        return f"O Discord negou ({erro.code}): {erro.text}\n{dica}"
    if isinstance(erro, aiohttp.ClientConnectionError):
        return "Não consegui falar com o Discord. Confere a internet: rede de trabalho ou escola costuma bloquear."
    if isinstance(erro, discord.HTTPException):
        return f"O Discord respondeu com erro ({erro.status}): {erro.text}"
    if isinstance(erro, discord.RateLimited):
        return (f"O Discord pediu uma pausa de {erro.retry_after / 60:.0f} min. Abre de novo depois disso, "
                "que continua de onde parou.")
    return None


@contextlib.contextmanager
def erros_explicados():
    """Troca o traceback pela explicação."""
    try:
        yield
    except KeyboardInterrupt:
        sys.exit("\nParei aqui.")
    except Exception as erro:
        frase = explicar(erro)
        if frase is None:
            raise
        sys.exit(f"\n{frase}")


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
