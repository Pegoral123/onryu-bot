"""Sobe o bot pro Railway, pra ele ficar ligado sem este PC. No Windows, é só abrir o subir.bat.

Só para no login, que é teu. Mudou o código do bot? Abre de novo, que a versão nova vai pro mesmo lugar.
"""
import asyncio
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request

from dotenv import dotenv_values

import montar
from comecar import ENV, HOSPEDADO, abrir, token_serve
from montar import PASTA, Parar

NOME = "onryu-bot"  # do projeto e do serviço lá no Railway
PLANOS = "https://railway.com/workspace/plans"

# A ferramenta oficial do Railway, sempre nesta versão, que é a que foi testada com este script.
VERSAO = "5.91.2"
ENDERECO = ("https://github.com/railwayapp/cli/releases/download/"
            f"v{VERSAO}/railway-v{VERSAO}-x86_64-pc-windows-gnu.tar.gz")
SHA256 = "c60a90e14a9959d0ddd8312fd9d75c4c5d38dc2163aec403c83c486c25382f73"

ACABOU = {"SUCCESS", "FAILED", "CRASHED", "REMOVED", "SKIPPED"}


# ---------------------------------------------------------------- a ferramenta
def baixar_ferramenta():
    """O caminho do railway. Fora do Windows, usa o que já estiver instalado."""
    if sys.platform != "win32":
        achado = shutil.which("railway")
        if not achado:
            raise Parar("Instala a ferramenta do Railway primeiro: https://docs.railway.com/guides/cli")
        return achado
    exe = PASTA / ".venv" / "railway" / f"railway-{VERSAO}.exe"
    if not exe.exists():
        print("Baixando a ferramenta oficial do Railway (8 MB)...")
        exe.parent.mkdir(exist_ok=True)
        exe.write_bytes(extrair(ENDERECO))
    return str(exe)


def extrair(endereco):
    """Baixa o pacote, confere se é mesmo o oficial e devolve o railway.exe que tá dentro."""
    try:
        with urllib.request.urlopen(endereco, timeout=60) as resposta:
            pacote = resposta.read()
    except OSError as erro:
        raise Parar(f"Não consegui baixar a ferramenta do Railway ({erro}). Confere a internet.") from None
    if hashlib.sha256(pacote).hexdigest() != SHA256:
        raise Parar("O arquivo que veio não é o oficial do Railway, então não vou usar. Tenta de novo mais tarde.")
    with tarfile.open(fileobj=io.BytesIO(pacote)) as tar:
        return tar.extractfile("railway.exe").read()


def chamar(exe, *args, entrada=None, na_tela=False):
    """Roda um comando do Railway. na_tela deixa ele conversar com você (login, escolher conta)."""
    opcoes = {}
    if not na_tela:
        opcoes = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
        opcoes |= {"input": entrada} if entrada is not None else {"stdin": subprocess.DEVNULL}
    return subprocess.run([exe, *args], cwd=PASTA, env=os.environ | {"RAILWAY_NO_AUTO_UPDATE": "1"}, **opcoes)


def exigir(fim, frase):
    """Para com a explicação do próprio Railway se o comando não deu certo."""
    if fim.returncode != 0:
        raise Parar(f"{frase} O Railway respondeu:\n{(fim.stderr or fim.stdout).strip()}")
    return fim.stdout


# ---------------------------------------------------------------- conta, projeto e serviço
def entrar(exe):
    if chamar(exe, "whoami").returncode == 0:
        return
    print("\nLogin no Railway\n"
          "   Ele vai abrir no navegador. Se for criar conta, usa a do GitHub: sem ela, o Railway\n"
          "   limita a rede do plano grátis. Depois volta aqui.\n")
    if chamar(exe, "login", na_tela=True).returncode != 0:
        raise Parar("O login não terminou. Abre o subir.bat de novo.")


def achar_servico(exe):
    servicos = json.loads(exigir(chamar(exe, "service", "list", "--json"), "Não consegui ler o projeto."))
    return next((s for s in servicos if s["name"] == NOME), None)


def criar_projeto(exe):
    print("\nCriando o projeto no Railway")
    while True:
        fim = chamar(exe, "init", "--name", NOME, "--json")
        if fim.returncode == 0:
            return
        if "select a plan" not in fim.stderr:
            break
        print("\n   O período de teste da tua conta venceu e ela tá sem plano. Vou abrir a página de planos:\n"
              "   - pra ficar de graça, desce até o fim da página e clica em Downgrade to Free;\n"
              "   - se essa opção não aparecer, o Railway só libera no Hobby, que é pago (US$ 5 por mês).")
        abrir(PLANOS)
        input("   Escolheu? Dá Enter. Pra deixar pra depois, é só fechar a janela. ")

    if "multiple workspaces" in fim.stderr:  # tem mais de uma conta ou equipe: ele pergunta em qual
        print()
        if chamar(exe, "init", "--name", NOME, na_tela=True).returncode == 0:
            return
        raise Parar("O Railway não deixou criar o projeto. O motivo tá aí em cima.")
    # O plano grátis só aceita um projeto. Se já tem um, o bot entra nele.
    lista = chamar(exe, "list", "--json")
    if lista.returncode == 0 and any(not p.get("deletedAt") for p in json.loads(lista.stdout)):
        print("\n   O Railway não deixou criar um projeto novo. Escolhe um dos teus, que o bot entra como mais\n"
              "   um serviço dentro dele, sem mexer no que já tem.\n")
        if chamar(exe, "link", na_tela=True).returncode == 0:
            return
    exigir(fim, "Não consegui criar o projeto.")


def preparar_projeto(exe):
    """Liga esta pasta a um projeto do Railway e cria o serviço do bot, se ainda não tiver."""
    fim = chamar(exe, "status", "--json")
    if fim.returncode != 0:
        if "railway link" not in fim.stderr:  # não é falta de projeto: é internet ou o Railway fora
            exigir(fim, "Não consegui ler o projeto.")
        criar_projeto(exe)
    if not achar_servico(exe):
        exigir(chamar(exe, "add", "--service", NOME, "--json"), "Não consegui criar o serviço do bot.")


def mandar_token(exe, token):
    # Vai pela entrada, e não escrito no comando, pra não ficar exposto na lista de programas do PC.
    exigir(chamar(exe, "variable", "set", "DISCORD_TOKEN", "--stdin", "--service", NOME, "--skip-deploys",
                  entrada=token), "Não consegui guardar o token no projeto.")


# ---------------------------------------------------------------- envio
def enviar(exe):
    """Manda o código e espera ficar no ar. Devolve o id do envio e como ele acabou."""
    print("\nMandando o código", end="", flush=True)
    fim = chamar(exe, "up", "--service", NOME, "--detach", "--json")
    if fim.returncode != 0:
        print()
        return None, (fim.stderr or fim.stdout).strip()
    envio, servico = json.loads(fim.stdout)["deploymentId"], {}
    for _ in range(180):  # 15 minutos
        servico = achar_servico(exe) or {}
        if servico.get("deploymentId") == envio and servico.get("status") in ACABOU:
            break
        print(".", end="", flush=True)
        time.sleep(5)
    print()
    return envio, servico.get("status")


def ligar_serverless(exe):
    """O plano grátis só aceita serviço nesse modo. O bot não dorme nele, porque nunca para de falar com o Discord."""
    servico = achar_servico(exe)
    projeto = json.loads(exigir(chamar(exe, "status", "--json"), "Não consegui ler o projeto."))
    for ambiente in (e["node"] for e in projeto["environments"]["edges"]):
        if any(s["node"]["serviceId"] == servico["id"] for s in ambiente["serviceInstances"]["edges"]):
            return chamar(exe, "api", "mutation($s: String!, $e: String!) { serviceInstanceUpdate("
                          "serviceId: $s, environmentId: $e, input: {sleepApplication: true}) }",
                          "--raw-var", f"s={servico['id']}", "--raw-var", f"e={ambiente['id']}").returncode == 0
    return False


def esperar_ligar(exe, envio):
    """Lê os registros de lá até o bot dizer que ligou. Devolve a linha dele, ou None."""
    linhas = []
    for _ in range(12):  # 1 minuto
        linhas = chamar(exe, "logs", envio, "--service", NOME, "--lines", "40").stdout.splitlines()
        achada = next((linha for linha in reversed(linhas) if "ligado em:" in linha), None)
        if achada:
            return achada.strip()
        time.sleep(5)
    print("\nO que o bot disse por lá:\n" + ("\n".join(linhas[-15:]) or "   (nada)"))
    return None


def main():
    with montar.erros_explicados():
        token = (dotenv_values(ENV).get("DISCORD_TOKEN") or "").strip()
        if not token or not asyncio.run(token_serve(token)):
            raise Parar("Abre o onryu.bat primeiro: é ele que cria o bot e guarda o token.")
        if not HOSPEDADO.exists():
            input("Se a janela do onryu.bat estiver aberta, fecha agora, senão ficam dois bots respondendo.\n"
                  "Fechou? Dá Enter. ")
        exe = baixar_ferramenta()
        entrar(exe)
        preparar_projeto(exe)
        mandar_token(exe, token)

        envio, estado = enviar(exe)
        if estado != "SUCCESS" and ligar_serverless(exe):
            print("Não foi de primeira. No plano grátis o Railway exige o modo Serverless, então liguei e vou\n"
                  "tentar mais uma vez.")
            envio, estado = enviar(exe)
        if estado != "SUCCESS":
            if envio:
                print(chamar(exe, "logs", envio, "--service", NOME, "--build", "--lines", "25").stdout)
            raise Parar(f"O Railway não colocou o bot no ar ({estado}). O motivo costuma estar nas linhas acima "
                        "ou no painel dele.")

        ligou = esperar_ligar(exe, envio)
        painel = chamar(exe, "open", "--print").stdout.strip()
        if not ligou:
            raise Parar(f"O código subiu, mas o bot não disse que ligou. Dá uma olhada no painel: {painel}")
        HOSPEDADO.write_text(
            f"O bot roda no Railway desde {datetime.date.today():%d/%m/%Y}: {painel}\n\n"
            "Enquanto este arquivo existir, o onryu.bat só atualiza o servidor do Discord e não liga outro\n"
            "bot neste PC (dois ligados respondem em dobro).\n\n"
            "Quer voltar a rodar no PC? Apaga o serviço no painel do Railway e depois apaga este arquivo.\n",
            encoding="utf-8")
        print(f"\n{ligou}\n\nPronto, o bot tá rodando no Railway e este PC pode ficar desligado.\n"
              "O onryu.bat agora só atualiza o servidor (textos, visual, canais), sem ligar outro bot aqui.\n"
              f"Painel: {painel}")


if __name__ == "__main__":
    main()
