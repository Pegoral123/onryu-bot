<p align="center">
  <img src="docs/capa.gif" alt="Olho do Onryu Brasil piscando, ao lado do nome do clã">
</p>

# Bot do Onryu Brasil

Bot de Discord do clã Onryu Brasil, do jogo ROB RUN. Ele recebe quem entra, guarda a ficha de cada jogador, controla o dinheiro do clã, abre calls na hora e avisa quando o jogo atualiza. Também monta o servidor inteiro, com cargos, canais, permissões e visual.

Feito em Python com [discord.py](https://github.com/Rapptz/discord.py) e [Pillow](https://github.com/python-pillow/Pillow). Roda na [Discloud](https://discloud.com), dentro dos 100 MB de memória do plano grátis.

## O que ele faz

### Recebe quem entra

1. A pessoa entra no servidor, ganha o cargo **Recruta** e é chamada no #apresentação.
2. Ela preenche a ficha com nick, ID do jogo, horário, anos de prisão no jogo e no que manda bem. O nick e o ID viram o apelido dela no servidor: `Kuro BR | 10482736`.
3. Depois da apresentação em call, a liderança clica em **Já se apresentou em call**. A pessoa vira **Lutador**, os canais do clã abrem e a carteirinha dela sai no #geral, com a foto do Discord dentro do olho.

<p><img src="docs/carteirinha.png" width="600" alt="Carteirinha de exemplo: a foto dentro do olho, o nick, o ID do jogo, os anos de prisão, o horário e no que a pessoa manda bem"></p>

### Cuida do caixa

Qualquer membro registra a venda: informa o total, marca quem participou e anexa o print, se tiver. O bot separa 20% para o clã, divide o resto em partes iguais, posta o recibo e atualiza o saldo. O painel mostra quais disputas o saldo já paga.

<p><img src="docs/caixa.png" width="600" alt="Painel do caixa de exemplo: saldo de 120.000, que já paga as disputas 3v3 e 6v6"></p>

Venda errada pode ser cancelada por quem registrou ou pela liderança, que também lança gastos, entradas e correções no saldo.

### Mostra o ranking e os IDs

O `/ranking` mostra quem tem mais anos de prisão no jogo, com a foto do primeiro colocado dentro do olho. O `/ids` lista o ID de cada um para chamar no jogo, começando por quem está na mesma call.

<p><img src="docs/ranking.png" width="600" alt="Ranking de exemplo: dez jogadores em ordem de anos de prisão, com o primeiro em destaque"></p>

### Abre call na hora

Quem entra em **Criar call** ganha uma call com o próprio nome. Dá para trocar o nome e o limite de pessoas, e ela some quando esvazia.

### Avisa quando o jogo atualiza

A cada 15 minutos o bot lê as notícias do ROB RUN na Steam. Quando sai update ou hotfix, ele traduz a nota pelo DeepL e posta no #atualizações, com o link da original. Se a tradução falhar, a nota sai em inglês na hora e é trocada depois, na mesma mensagem.

### Monta o servidor

O `estrutura.py` descreve cargos, canais e permissões, e as pastas `textos/` e `imagens/` guardam a mensagem de abertura de cada canal. O `montar.py` mostra o que vai fazer, espera a confirmação e aplica só a diferença. Ele não apaga nem renomeia o que já existia no servidor.

## Comandos

| Comando | O que mostra | Quem vê a resposta |
| --- | --- | --- |
| `/caixa` | O saldo do clã, com os botões **Registrar venda** e **Mexer no saldo** | Só quem digitou |
| `/ids` | O ID de cada membro no jogo, ou só o da pessoa escolhida | Só quem digitou |
| `/ranking` | Quem tem mais anos de prisão, com o botão **Atualizar meus anos** | Todo mundo no canal |

## Por dentro

- **Sem banco de dados.** Quem guarda tudo é o próprio Discord: a ficha é uma mensagem no #apresentação, o saldo é a última linha do extrato no #caixa e cada botão carrega o ID de que precisa. Depois de reiniciar, os botões antigos e o saldo continuam valendo.
- **Cabe em 100 MB.** As imagens são desenhadas uma por vez, o nick sai letra por letra e os prints passam pelo disco em pedaços. Num teste com esse limite, 4 vendas com print, 3 rankings e 4 fichas ao mesmo tempo ficaram perto de 60 MB.
- **Uma função por arquivo.** Cada recurso mora em `recursos/`. Para criar outro, basta adicionar o arquivo e pôr o nome na lista do `bot.py`.
- **Envio automático.** O `subir.py` empacota só o que o bot usa, manda pela API da Discloud e espera ele avisar que ligou. A chave da Discloud não vai junto.

## Como rodar

Precisa do Python 3.11 ou mais novo.

**No Windows:** dois cliques no `onryu.bat`. Ele instala o que falta, ajuda a criar o bot, monta o servidor e liga tudo. Para hospedar na Discloud, é o `subir.bat`.

**Em qualquer sistema:** crie o bot no [portal do Discord](https://discord.com/developers/applications), ligue o **Server Members Intent** na aba **Bot** e rode:

```bash
git clone https://github.com/Pegoral123/onryu-bot
cd onryu-bot
python -m venv .venv
source .venv/bin/activate     # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # cole o token do bot neste arquivo
python montar.py convite      # link para colocar o bot no servidor
python montar.py aplicar      # mostra o plano e monta depois do SIM
python bot.py
```

O `.env` guarda o token e a chave do DeepL, que é opcional, e já está no `.gitignore`. O passo a passo completo, como mudar os textos e o visual e o que fazer quando dá erro estão no [LEIA-ME.md](LEIA-ME.md).

## Arquivos

| Onde | O que é |
| --- | --- |
| `bot.py` | Entrada do bot: carrega os recursos e registra os comandos |
| `recursos/` | Apresentação, carteirinha, caixa, calls, IDs, ranking e atualizações do jogo |
| `estrutura.py` | Cargos, canais e permissões do servidor |
| `montar.py` e `visual.py` | Aplicam a estrutura, os textos e as imagens no Discord |
| `comecar.py` e `onryu.bat` | Instalação guiada |
| `subir.py` e `subir.bat` | Envio para a Discloud |
| `textos/`, `imagens/` e `fontes/` | Texto dos canais, arte do clã e a fonte das imagens |

Cada versão do bot é um commit, da v1 em diante, no [histórico](https://github.com/Pegoral123/onryu-bot/commits/main).

---

Os dados das imagens são de exemplo. ROB RUN é um jogo da Kefir, e este é um projeto do clã, sem ligação com o estúdio. A fonte Dela Gothic One usa a [licença OFL](fontes/OFL.txt).
