# Discord do Onryu Brasil

Cria os cargos, os canais, as permissões e os textos de uma vez, e liga o bot do clã.

## Jeito rápido (Windows)

Dois cliques no `onryu.bat`. Ele instala o que precisa, monta o servidor e liga o bot. Só para em três pontos, que têm que ser você:

1. **Token:** ele abre o portal do Discord. Você cria o bot, copia o token na aba **Bot** e cola na janela.
2. **Servidor:** você cria o servidor no Discord e autoriza o bot na página que ele abre.
3. **Confirmação:** ele mostra o que vai fazer e espera você digitar SIM.

Fechou no meio? Abre de novo, que ele continua de onde parou. Depois de tudo pronto, é o mesmo arquivo que liga o bot. Ele fica ligado enquanto a janela estiver aberta.

O bot liga assim que os canais existem. O visual (nomes, páginas, emojis e cores) entra depois, com ele já funcionando. Pode levar uns minutos, porque o Discord limita o ritmo.

Em servidor recém-criado, os canais que o Discord põe sozinho saem pra dar lugar aos do clã. Se alguém já escreveu lá, ou se o servidor é antigo, nada é apagado.

## Deixar o bot ligado sem o PC (Discloud)

Fecha a janela do `onryu.bat` e dá dois cliques no `subir.bat`. Na primeira vez ele abre o painel da Discloud e pede a chave da tua conta, que fica em **Ferramentas > Chaves de API**. Aí ele manda o bot, espera ligar e mostra quanta memória tá usando.

| Situação | O que fazer |
| --- | --- |
| Mudou o código do bot | `subir.bat` de novo. Ele não pergunta mais nada e troca a versão no mesmo lugar |
| Mudou texto, visual, canal ou cargo | `onryu.bat`, como antes. Com o bot hospedado, ele só atualiza o servidor e não liga outro bot no PC |
| O bot caiu | `subir.bat` de novo, ou liga pelo painel. O plano grátis não religa sozinho e apaga o que passar 30 dias desligado |
| Quer voltar a rodar no PC | Apaga o bot no painel da Discloud e o arquivo `hospedado.txt` desta pasta |

O plano grátis dá 100 MB de memória. O bot usa uns 40 MB parado e chega perto de 60 MB desenhando carteirinha. Ele desenha uma de cada vez, porque três juntas passavam do limite. Nome, memória e versão do Python ficam no `discloud.config`.

O token do bot vai dentro do envio, junto com a chave do DeepL, se tiver. A chave da Discloud fica no `.env` do teu PC e não sobe.

## Mudar o visual e os textos

Edita o arquivo, fecha a janela do bot e abre o `onryu.bat` de novo. Ele mostra só o que mudou, pede o SIM e atualiza a mensagem que já existe, sem mandar outra.

| Quer mudar | Onde |
| --- | --- |
| Texto das regras ou da abertura de um canal | `textos/` |
| Ícone de canal, cor de cargo, ou criar canal e cargo novo | `estrutura.py` |
| Faixa de um canal | `imagens/faixas/` |
| Desenho ao lado de cada regra | `imagens/selos/` e a lista `selos` no `estrutura.py` |
| Emojis do clã | `imagens/emojis/` (o nome do arquivo vira o nome do emoji) |

O `textos/primeiros_passos.md` é diferente: quem mostra ele é o bot, no fim da ficha. Mudou esse, abre o `subir.bat`.

Num texto, `#avisos` vira link pro canal e `:onryu_sim:` vira o emoji. Na página cabem até 10 regras, e da 9ª em diante saem sem desenho.

O script só mexe no que ele criou. Trocou um nome ou uma cor pelo próprio Discord? Ele respeita e não desfaz. Só não tira a palavra do canal: o bot acha o #apresentação e o #geral pelo nome.

# Na mão, passo a passo

É o mesmo caminho do `onryu.bat`, um comando de cada vez. O `montar.py` não apaga, não renomeia e não move nada que já existia no servidor.

## 1. Criar o bot

1. Entra em https://discord.com/developers/applications e clica em **New Application**.
2. Na aba **Bot**, clica em **Reset Token** e copia o token.
3. Copia o `.env.example` com o nome `.env` e cola o token depois de `DISCORD_TOKEN=`.

O token é a senha do bot. Não manda pra ninguém e não sobe pro GitHub (o `.gitignore` já cuida disso). Se vazar, clica em Reset Token de novo.

## 2. Instalar

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 3. Testar num servidor seu

Cria um servidor vazio no Discord, só pra ver o resultado antes de mexer no do clã.

```
python montar.py convite     (abre o link e escolhe o servidor de teste)
python montar.py             (mostra o plano, não mexe em nada)
python montar.py aplicar     (monta, depois de você digitar SIM)
```

Mudou alguma coisa nos arquivos? Roda `python montar.py aplicar` de novo, que ele aplica só a diferença. `python montar.py desfazer` apaga tudo o que ele criou.

## 4. Montar no servidor do clã

1. Roda `python montar.py desfazer` no servidor de teste e tira o bot de lá.
2. Abre o link do `convite` e escolhe o servidor do clã. Quem abre precisa da permissão **Gerenciar servidor**. Se for o líder, deixa **Public Bot** ligado na aba Bot.
3. Roda `python montar.py` e confere o plano com a liderança.
4. Roda `python montar.py aplicar --icone`. Sem o `--icone`, o ícone do servidor continua o antigo.

Depois de montar:

- Dá o cargo **Lutador** pra quem já é do clã. Sem ele a pessoa não vê #ação, #caixa, os trios e Guerra.
- Se o servidor já tinha canais, os blocos novos ficam embaixo deles. Arrasta pra cima.
- Se não for usar o bot pra mais nada, tira ele do servidor.

## 5. Ligar o bot de apresentação

1. No portal do Discord, na aba **Bot**, desce até **Privileged Gateway Intents** e liga o **Server Members Intent**. Sem isso o bot não vê quem entra.
2. O bot já tava no servidor antes desta versão? Liga **Gerenciar apelidos** no cargo dele, em Configurações do servidor > Cargos. Quem usa o link do `convite` agora já recebe essa permissão.
3. Roda `python bot.py` e deixa a janela aberta. Ctrl+C desliga.

O que ele faz:

- **Menu do clã**: a mensagem fixada no #geral tem um botão pra cada coisa. O `/menu` abre os mesmos botões em qualquer canal, só pra quem digitou.
- Quem entra no servidor ganha **Recruta** e é chamado no #apresentação.
- A pessoa clica em **Preencher ficha**: nick, ID no jogo, horário, anos de prisão e no que manda bem. O nick e o ID viram o apelido dela no servidor, assim: `pegoral | 10482736`.
- No fim da ficha, o novato vê os **primeiros passos**, só ele: regras, call, canais e menu. A ficha só vai pra liderança depois que ele clica em **Li e aceito**, e a hora do aceite fica anotada nela. Quem já é do clã não passa por isso, e ficha de antes dessa versão continua valendo.
- Depois da call, um Oficial ou o Líder clica em **Já se apresentou em call** e diz quem chamou. A pessoa vira **Lutador** e a carteirinha dela sai no #geral, com os botões **Meus avisos** e **Abrir o menu**.
- Quem já é do clã também pode preencher. A carteirinha sai junto com a ficha, sem precisar de liberação.
- Mudou de nick ou subiu os anos de prisão? Preenche de novo. A ficha já abre com o que tinha, e tudo muda junto.
- `/ids` lista o ID no jogo do clã todo, com quem tá na tua call em primeiro. Dá pra pedir o de uma pessoa só. Só quem digitou vê a resposta.
- **Botão direito na pessoa > Apps > Ver ficha** mostra a carteirinha e o ID dela, pronto pra copiar. No celular, é segurar o dedo na pessoa.
- **Bora** (botão do menu ou `/bora`): avisa no #geral que você quer jogar. Fechou 3, ele chama os três com os IDs e abre a call do trio. O convite some sozinho em 1 hora.
- **SOS** (botão do menu ou `/sos`): tão atacando tua base. Ele chama no #ação quem tá online, com teu ID, e abre uma call. Quem vai clica em **Tô indo**.
- **Meus avisos** (botão do menu): cada um marca do que quer ser chamado: Bora, SOS até offline, wipe e atualização do jogo. Cada aviso é um cargo com 🔔, sem permissão nenhuma.
- **Placar**: os dois canais travados no topo da lista mostram o saldo do clã e quanto falta pro wipe. O bot troca o nome deles sozinho.
- **Marcar wipe** (liderança, na mensagem fixada do #liderança): põe o dia que o servidor do jogo começou, o dia que ele termina e a hora, tudo no horário de Brasília. O bot mostra no #avisos em que dia ele tá, conta na lateral quanto falta e avisa um dia antes e na hora. Errou uma data? Clica de novo, que o formulário já abre com o que tá valendo. Depois do wipe, marca com o servidor novo.
- **Marcar reunião** (liderança, no mesmo lugar): escolhe dia, hora e assunto. Ele avisa o clã no #avisos, chama de novo na hora e anota quem passou pelo canal de voz Reunião. Quem não pode ir clica em **Não vou poder**. Quando a call fica 15 minutos vazia, a liderança recebe quem foi, quem avisou e quem faltou.
- `/ranking` mostra quem tem mais anos de prisão, pelo que cada um pôs na ficha. O botão **Atualizar meus anos**, embaixo dele, muda o número na ficha, na carteirinha e no ranking.
- No fim do #caixa fica o painel do **saldo do clã**, com o que ele já banca de disputa. O `/caixa` abre o mesmo painel em outro canal, só pra quem digitou.
  - **Registrar venda** (qualquer um do clã): põe o total, marca quem participou e, se tiver, o print. O bot separa os 20%, divide o resto igual e posta o recibo. Se a divisão não for exata, o que sobra fica pro clã.
  - **Cancelar venda**, embaixo do recibo: quem registrou ou a liderança. A parte do clã sai do saldo.
  - **Mexer no saldo** (liderança): lança gasto, entrada, ou acerta o valor. É por ele que se põe o saldo de hoje e se zera no wipe.
- No **#atualizações** ele avisa quando o ROB RUN atualiza. De 15 em 15 minutos olha a página do jogo na Steam e, se saiu update ou hotfix, posta o que mudou com o link da nota original. Só chama quem marcou **Atualização**, e prêmio ou promoção fica de fora.
  - **Pra sair em português** ele usa o DeepL, que tem plano grátis (Developer: 1 milhão de letras no total, e as notas gastam umas 10 mil por mês). O `subir.bat` pede a chave uma vez.
  - **Sem a chave**, ou se o DeepL falhar, a nota sai em inglês. Quando a tradução funcionar, ele troca na mesma mensagem.
- Quem entra em **➕・Criar call** ganha uma call na hora, e ela some quando esvazia. Dá pra abrir pelo menu também: aí ela espera 15 minutos alguém entrar.
- `/call` edita essa call de qualquer canal: o nome e quantas pessoas cabem. O botão **Editar call**, no menu e no chat dela, faz a mesma coisa. Pode editar quem criou, a liderança e, se quem criou saiu, quem ficou nela. O dono também muda pela engrenagem do canal.

O saldo não fica em banco de dados: é o último valor escrito pelo bot no #caixa, como num extrato. Por isso, não apaga as mensagens dele lá. Os 20% e o preço de cada disputa se mudam no começo do `recursos/caixa.py`. De quanto em quanto tempo ele olha a Steam, no começo do `recursos/atualizacoes.py`.

A data do wipe e as reuniões também não ficam em banco: elas moram nos avisos do #avisos. Apagou o aviso, acabou a contagem ou a reunião. Se as datas não derem 7 dias, o bot marca e pede pra conferir. Se a Kefir mudar isso, o número tá no começo do `recursos/wipe.py`.

O Criar call só funciona com o bot ligado: com ele desligado, é um canal de voz comum. As calls que já existem continuam, e depois que ele religa as vazias somem em alguns minutos. Quem pode usar é o `ve` do canal no `estrutura.py`, e as opções de limite estão no começo do `recursos/calls.py`.

Pra ver um exemplo sem ligar o bot, roda `python -m recursos.carteirinha` ou `python -m recursos.ranking`. O título do ranking, "Ficha suja", se muda no `recursos/ranking.py`. A fonte dela é a Dela Gothic One, livre pra usar (licença em `fontes/OFL.txt`).

Desligou e ligou de novo, os botões antigos continuam valendo. Quem entrou com o bot desligado não é chamado, mas pode clicar no botão fixado do #apresentação.

Pra dar uma função nova ao bot, cria um arquivo em `recursos` e põe o nome na lista do `bot.py`.

## Se der erro

- **"O aplicativo não respondeu"**: o bot tá desligado. Abre o `onryu.bat` e deixa a janela aberta (ou, se ele roda na Discloud, abre o `subir.bat`). Trocar o nome ou a foto do bot não causa isso.
- **O bot não troca o apelido**: liga **Gerenciar apelidos** no cargo dele e deixa esse cargo acima dos outros. No dono do servidor o Discord nunca deixa: ele troca o próprio na mão.
- **"Esta interação falhou" num botão do menu**: o bot que tá na Discloud ainda é o antigo. Abre o `subir.bat`.
- **Falta o placar, ou o Meus avisos diz que falta cargo**: abre o `onryu.bat`, que ele cria.
- **O saldo da lateral tá atrasado**: o Discord só deixa trocar o nome de um canal 2 vezes a cada 10 minutos. Ele se acerta sozinho, e no #caixa o número tá sempre certo.
- **A call não troca de nome**: é o mesmo limite de 2 vezes a cada 10 minutos. O bot avisa, e o nome entra sozinho quando o Discord liberar.
- **Um comando com barra ou o Ver ficha não aparece**: fecha e abre o Discord. Se continuar, olha o registro no painel da Discloud, que o bot diz por que não entrou.
- **Não saiu nada no #atualizações**: quem cria o canal é o `onryu.bat`. Se ele já existe, olha o registro no painel da Discloud, que o bot escreve lá se a Steam ou o DeepL recusar.
- **O Criar call não cria**: o bot tá desligado, ou o cargo dele não tem **Gerenciar canais**, **Mover membros** e **Conectar**. A janela do bot (ou o registro no painel da Discloud) diz qual foi o caso.
- **O bot não troca o cargo**: em Configurações do servidor > Cargos, o cargo do bot tem que estar acima de Recruta e Lutador.
- **"exige 2FA"**: o servidor pede verificação em duas etapas de quem modera. Ativa na conta que criou o bot.
- **"Missing Permissions"**: em Configurações do servidor > Cargos, arrasta o cargo do bot pra cima dos outros.
- **Caiu no meio**: roda `aplicar` de novo. Ele continua de onde parou, sem repetir canal nem mensagem.
