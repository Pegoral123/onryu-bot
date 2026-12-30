"""Sobe o bot pra Discloud, pra ele ficar ligado sem este PC. No Windows, é só abrir o subir.bat.

Só para na primeira vez, pra você colar a chave da tua conta. Mudou o código do bot? Abre de novo,
que a versão nova entra no lugar da antiga.
"""
import asyncio
import contextlib
import datetime
import io
import re
import zipfile
from getpass import getpass

import aiohttp
from dotenv import dotenv_values, set_key

import montar
from comecar import ENV, HOSPEDADO, abrir, token_serve
from montar import PASTA, Parar
from recursos.atualizacoes import SemTraducao, chamar_deepl

API = "https://api.discloud.app/v2"  # https://docs.discloud.com/api-and-sdks/api-overview
PAINEL = "https://discloud.com/dashboard"
NOME = dotenv_values(PASTA / "discloud.config")["NAME"]  # é por ele que se acha o bot na conta

# O que o bot usa lá. O resto da pasta (chave da Discloud, .bat, montagem.json) não sai do PC.
VAI = ["discloud.config", "requirements.txt", "bot.py", "estrutura.py", "montar.py", "visual.py",
       "recursos", "textos", "imagens", "fontes"]


class Recusa(Parar):
    """A Discloud respondeu que não."""
    def __init__(self, codigo, frase):
        super().__init__(f"A Discloud não aceitou ({codigo}): {frase}")
        self.codigo = codigo


async def pedir(sessao, metodo, caminho, pacote=None):
    """Uma chamada na API deles. Devolve a resposta, ou para com a explicação."""
    while True:
        corpo = None
        if pacote:
            corpo = aiohttp.FormData()
            corpo.add_field("file", pacote, filename="onryu.zip", content_type="application/zip")
        try:
            async with sessao.request(metodo, API + caminho, data=corpo) as resposta:
                if resposta.status == 429:  # pedido demais: eles dizem quantos segundos esperar
                    await asyncio.sleep(min(int(resposta.headers.get("ratelimit-reset") or 30), 60) + 1)
                    continue
                dados = await resposta.json(content_type=None) or {}
        except aiohttp.ClientConnectionError:
            raise Parar("Não consegui falar com a Discloud. Confere a internet.") from None
        except (ValueError, asyncio.TimeoutError):
            raise Parar("A Discloud não respondeu direito. Espera uns minutos e abre o subir.bat de novo.") from None
        if dados.get("status") != "ok":
            raise Recusa(resposta.status, "\n".join(filter(None, [dados.get("message"), dados.get("logs")])))
        return dados


# ---------------------------------------------------------------- conta
async def chave_serve(sessao, chave):
    sessao.headers["api-token"] = chave
    try:
        await pedir(sessao, "GET", "/user")
    except Recusa as erro:
        if erro.codigo == 401:
            return False
        raise
    return True


async def entrar(sessao):
    """Usa a chave do .env. Se não tiver ou não valer mais, pede uma e guarda lá."""
    chave = dotenv_values(ENV).get("DISCLOUD_TOKEN")
    if chave and await chave_serve(sessao, chave):
        return
    print("\nA chave da tua conta na Discloud\n"
          "   Tô abrindo o painel deles. Lá:\n"
          "   - entra na tua conta, ou cria uma;\n"
          "   - no menu da esquerda, abre Ferramentas, clica em Chaves de API e copia a chave.")
    abrir(PAINEL)
    while True:
        chave = "".join(getpass("   Cola a chave aqui e dá Enter (ela não aparece na tela): ").split())
        if chave and await chave_serve(sessao, chave):
            break
        print("   A Discloud recusou. Copia a chave de novo e cola aqui.")
    set_key(ENV, "DISCLOUD_TOKEN", chave, quote_mode="never")
    print("   Chave certa. Guardei no .env, só no teu PC.")


async def chave_do_deepl():
    """A chave que traduz as notas do jogo. Pergunta uma vez só, e dá pra pular."""
    chave = dotenv_values(ENV).get("DEEPL_KEY")
    if chave is not None:  # vazia quer dizer que já perguntei e a resposta foi não
        return chave.strip()
    print("\nTradução das atualizações do jogo (opcional)\n"
          "   O bot posta as notas do ROB RUN no #atualizações. Pra sair em português, ele usa o DeepL:\n"
          "   - cria a conta no plano Developer, que é grátis: https://www.deepl.com/pro#api\n"
          "   - copia a chave: https://www.deepl.com/your-account/keys\n"
          "   Não quer agora? Só dá Enter, que a nota sai em inglês.")
    # Uma sessão só pra ele: a outra leva a chave da Discloud em toda chamada.
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as sessao:
        while chave := "".join(getpass("   Cola a chave aqui e dá Enter (ela não aparece na tela): ").split()):
            try:
                await chamar_deepl(sessao, chave, "/v2/usage")
            except SemTraducao as erro:
                if erro.codigo == 403:
                    print("   O DeepL recusou. Copia a chave de novo, ou só dá Enter pra deixar pra depois.")
                    continue
            except (aiohttp.ClientError, asyncio.TimeoutError):
                print("   Não consegui falar com o DeepL agora. Guardei a chave sem conferir.")
            break
    set_key(ENV, "DEEPL_KEY", chave, quote_mode="never")
    print("   Guardei no .env. Ela vai pra Discloud junto com o bot, que é quem traduz." if chave else
          "   Beleza, em inglês. Pra mudar depois, apaga a linha DEEPL_KEY do .env e abre o subir.bat de novo.")
    return chave


async def achar_bot(sessao):
    """O id do bot na conta, se ele já subiu antes."""
    if not (await pedir(sessao, "GET", "/user"))["user"]["apps"]:
        return None
    apps = (await pedir(sessao, "GET", "/app/all"))["apps"]
    return next((app["id"] for app in apps if app["name"] == NOME), None)


# ---------------------------------------------------------------- envio
def empacotar(token, deepl=""):
    """O zip do bot. O .env vai junto só com o que o bot lê: o token dele e a chave da tradução, se tiver."""
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome in VAI:
            for arquivo in [PASTA / nome, *(PASTA / nome).rglob("*")]:
                if arquivo.is_file() and "__pycache__" not in arquivo.parts:
                    pacote.write(arquivo, arquivo.relative_to(PASTA).as_posix())
        env = zipfile.ZipInfo(".env")
        env.external_attr = 0o644 << 16  # sem isso ele chega lá trancado pro dono do arquivo
        pacote.writestr(env, f"DISCORD_TOKEN={token}\n" + (f"DEEPL_KEY={deepl}\n" if deepl else ""))
    return saida.getvalue()


async def registro(sessao, bot):
    """O que o bot escreveu por lá. Vazio se ainda não tem nada."""
    with contextlib.suppress(Recusa):
        return (await pedir(sessao, "GET", f"/app/{bot}/logs"))["apps"]["terminal"]["big"] or ""
    return ""


def ultima_vez(texto):
    """A última linha em que o bot disse que ligou, sem a data que a Discloud põe na frente."""
    achados = re.findall(r"\d\d/\d\d \d\d:\d\d:\d\d .+ ligado em: .+", texto)
    return achados[-1].strip() if achados else None


async def esperar_ligar(sessao, bot, antes):
    """Espera o bot dizer que ligou, numa linha diferente da que já tava lá."""
    print("Esperando ele ligar", end="", flush=True)
    texto = ""
    for volta in range(36):  # 3 minutos
        texto = await registro(sessao, bot)
        if ultima_vez(texto) not in (None, antes):
            print()
            return ultima_vez(texto)
        if volta == 4 and not (await pedir(sessao, "GET", f"/app/{bot}"))["apps"]["online"]:
            with contextlib.suppress(Recusa):  # tava desligado antes do envio
                await pedir(sessao, "PUT", f"/app/{bot}/start")
        print(".", end="", flush=True)
        await asyncio.sleep(5)
    print("\n\nO que o bot escreveu por lá:\n" + ("\n".join(texto.splitlines()[-15:]) or "   (nada)"))
    if (await pedir(sessao, "GET", f"/app/{bot}"))["apps"]["ramKilled"]:
        raise Parar("A Discloud desligou o bot porque ele passou do limite de memória do plano.")
    raise Parar(f"O código subiu, mas o bot não disse que ligou. Dá uma olhada no painel: {PAINEL}")


async def subir(token):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=900)) as sessao:
        await entrar(sessao)
        deepl = await chave_do_deepl()
        bot = await achar_bot(sessao)
        antes = ultima_vez(await registro(sessao, bot)) if bot else None
        print("\nMandando o bot. Pode levar uns minutos, porque eles instalam tudo por lá...")
        if bot:
            await pedir(sessao, "PUT", f"/app/{bot}/commit", empacotar(token, deepl))
        else:
            bot = (await pedir(sessao, "POST", "/upload", empacotar(token, deepl)))["app"]["id"]
        ligou = await esperar_ligar(sessao, bot, antes)
        return ligou, (await pedir(sessao, "GET", f"/app/{bot}/status"))["apps"]["memory"]


def main():
    with montar.erros_explicados():
        token = (dotenv_values(ENV).get("DISCORD_TOKEN") or "").strip()
        if not token or not asyncio.run(token_serve(token)):
            raise Parar("Abre o onryu.bat primeiro: é ele que cria o bot e guarda o token.")
        if not HOSPEDADO.exists():
            input("Se a janela do onryu.bat estiver aberta, fecha agora, senão ficam dois bots respondendo.\n"
                  "Fechou? Dá Enter. ")
        ligou, memoria = asyncio.run(subir(token))
        HOSPEDADO.write_text(
            f"O bot roda na Discloud desde {datetime.date.today():%d/%m/%Y}: {PAINEL}\n\n"
            "Enquanto este arquivo existir, o onryu.bat só atualiza o servidor do Discord e não liga outro\n"
            "bot neste PC (dois ligados respondem em dobro).\n\n"
            "Quer voltar a rodar no PC? Apaga o bot no painel da Discloud e depois apaga este arquivo.\n",
            encoding="utf-8")
        print(f"\n{ligou}\nMemória: {memoria}\n\n"
              "Pronto, o bot tá rodando na Discloud e este PC pode ficar desligado.\n"
              "O onryu.bat agora só atualiza o servidor (textos, visual, canais), sem ligar outro bot aqui.\n"
              "Se um dia ele cair, o plano grátis não liga de novo sozinho: abre o subir.bat, ou liga pelo painel:\n"
              f"{PAINEL}")


if __name__ == "__main__":
    main()
