"""O servidor inteiro descrito em dados. Quer mudar cargo, cor, canal, ícone ou limite? É aqui.

Quem vê e quem escreve usa a hierarquia: "Lutador" quer dizer Lutador, Oficial e Líder.
"todos" inclui quem ainda não tem cargo nenhum.

O "icone" vai na frente do nome no Discord: "ação" aparece como "🎯・ação". Pra achar o canal
o bot ignora o enfeite. "faixa" e "texto" são a página de abertura do canal, e "botoes" é o que vai
embaixo dela (ver visual.py).
"""

HIERARQUIA = ["Líder", "Oficial", "Lutador", "Recruta"]

# Do mais alto pro mais baixo: a ordem de criação vira a ordem no Discord.
CARGOS = [
    {
        "nome": "Líder",
        "cor": 0xFFC20E,
        "separado": True,
        "permissoes": [
            "manage_guild", "manage_channels", "manage_roles",
            "kick_members", "ban_members", "moderate_members",
            "manage_messages", "pin_messages", "mention_everyone",
            "mute_members", "move_members",
        ],
    },
    {
        "nome": "Oficial",
        "cor": 0x2EB867,
        "separado": True,
        "permissoes": [
            "moderate_members", "manage_messages", "pin_messages",
            "mute_members", "move_members",
        ],
    },
    {"nome": "Lutador", "cor": 0x7C97FF, "separado": True},
    {"nome": "Recruta", "cor": 0xBAAF95, "separado": True},
    {"nome": "Trio 1", "cor": 0xFFC20E, "mencionavel": True},
    {"nome": "Trio 2", "cor": 0x2EB867, "mencionavel": True},
    {"nome": "Trio 3", "cor": 0x7C97FF, "mencionavel": True},
    # Os de "Meus avisos" (ver recursos/avisos.py). Não dão permissão nenhuma: servem pro bot chamar quem marcou.
    {"nome": "🔔 Bora"},
    {"nome": "🔔 SOS"},
    {"nome": "🔔 Wipe"},
    {"nome": "🔔 Atualização"},
]

CANAIS = [
    # --- Placar: sem bloco, fica no topo da lista. Ninguém entra, e o bot escreve no nome dele: "Saldo: 120.000",
    # "Wipe em 2 dias" (ver recursos/placar.py).
    {"bloco": None, "nome": "Saldo", "icone": "💰", "voz": True, "ve": "Lutador", "travado": True},
    {"bloco": None, "nome": "Wipe", "icone": "⏳", "voz": True, "ve": "todos", "travado": True},

    # --- Começo
    {"bloco": "Começo", "nome": "regras", "icone": "📜", "ve": "todos", "escreve": "Líder",
     "topico": "Entrou no clã, fechou com isso aqui.",
     "faixa": "regras.gif", "texto": "regras.md",
     "selos": ["casa", "escudo", "grana", "fala", "mira", "trio", "pessoa", "agenda"]},  # um por regra
    {"bloco": "Começo", "nome": "avisos", "icone": "📢", "ve": "todos", "escreve": "Oficial",
     "topico": "Reunião, wipe e disputa marcada.", "marca_todos": True,
     "faixa": "avisos.gif", "texto": "avisos.md"},
    {"bloco": "Começo", "nome": "apresentação", "icone": "🪪", "ve": "todos", "escreve": "todos",
     "topico": "Novato preenche a ficha aqui antes da call.",
     "faixa": "apresentacao.gif", "texto": "ficha.md", "botoes": "ficha", "fixar": True},
    {"bloco": "Começo", "nome": "atualizações", "icone": "🛠️", "ve": "todos", "escreve": "Líder",
     "topico": "O que mudou no ROB RUN, direto da Steam.",
     "faixa": "atualizacoes.gif", "texto": "atualizacoes.md"},

    # --- Clã
    {"bloco": "Clã", "nome": "geral", "icone": "💬", "ve": "todos", "escreve": "todos",
     "topico": "Conversa do dia.",
     "faixa": "geral.gif", "texto": "geral.md", "botoes": "menu", "fixar": True},
    {"bloco": "Clã", "nome": "ação", "icone": "🎯", "ve": "Lutador", "escreve": "Lutador",
     "topico": "Venda, banco e disputa: quem coleta, quem defende, que horas.",
     "faixa": "acao.gif", "texto": "acao.md", "fixar": True},
    {"bloco": "Clã", "nome": "caixa", "icone": "💰", "ve": "Lutador", "escreve": "Lutador",
     "topico": "Um acerto por mensagem, com print. 20% do clã, 80% de quem participou.",
     "faixa": "caixa.gif", "texto": "caixa.md", "fixar": True},
    {"bloco": "Clã", "nome": "clipes", "icone": "🎬", "ve": "todos", "escreve": "todos",
     "topico": "Jogada boa e vergonha alheia.",
     "faixa": "clipes.gif", "texto": "clipes.md"},

    # --- Voz (os trios têm a mesma cor no canal e no cargo)
    {"bloco": "Voz", "nome": "Resenha", "icone": "🎧", "voz": True, "ve": "todos"},
    {"bloco": "Voz", "nome": "Reunião", "icone": "📋", "voz": True, "ve": "todos"},
    {"bloco": "Voz", "nome": "Trio 1", "icone": "🟡", "voz": True, "ve": "Lutador", "limite": 3},
    {"bloco": "Voz", "nome": "Trio 2", "icone": "🟢", "voz": True, "ve": "Lutador", "limite": 3},
    {"bloco": "Voz", "nome": "Trio 3", "icone": "🔵", "voz": True, "ve": "Lutador", "limite": 3},
    {"bloco": "Voz", "nome": "Guerra", "icone": "⚔️", "voz": True, "ve": "Lutador", "limite": 12},
    # Quem entra aqui ganha uma call na hora (ver recursos/calls.py). Elas nascem logo embaixo.
    {"bloco": "Voz", "nome": "Criar call", "icone": "➕", "voz": True, "ve": "Lutador"},

    # --- Liderança
    {"bloco": "Liderança", "nome": "liderança", "icone": "👑", "ve": "Oficial", "escreve": "Oficial",
     "topico": "Avisos dados, indicação de novato e treta em aberto.",
     "faixa": "lideranca.gif", "texto": "lideranca.md", "botoes": "lideranca", "fixar": True},
]
