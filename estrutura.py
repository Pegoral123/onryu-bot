"""O servidor inteiro descrito em dados. Quer mudar cargo, canal ou limite? É aqui.

Quem vê e quem escreve usa a hierarquia: "Lutador" quer dizer Lutador, Oficial e Líder.
"todos" inclui quem ainda não tem cargo nenhum.
"""

HIERARQUIA = ["Líder", "Oficial", "Lutador", "Recruta"]

# Do mais alto pro mais baixo: a ordem de criação vira a ordem no Discord.
CARGOS = [
    {
        "nome": "Líder",
        "cor": 0xFFC61A,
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
    {"nome": "Lutador", "separado": True},
    {"nome": "Recruta", "cor": 0x95A0A6, "separado": True},
    {"nome": "Trio 1", "mencionavel": True},
    {"nome": "Trio 2", "mencionavel": True},
    {"nome": "Trio 3", "mencionavel": True},
]

CANAIS = [
    # --- Começo
    {"bloco": "Começo", "nome": "regras", "ve": "todos", "escreve": "Líder",
     "topico": "Entrou no clã, fechou com isso aqui.",
     "imagem": "capa.png", "texto": "regras.md"},
    {"bloco": "Começo", "nome": "avisos", "ve": "todos", "escreve": "Oficial",
     "topico": "Reunião, wipe e disputa marcada.", "marca_todos": True},
    {"bloco": "Começo", "nome": "apresentação", "ve": "todos", "escreve": "todos",
     "topico": "Novato preenche a ficha aqui antes da call.",
     "texto": "ficha.md", "fixar": True},

    # --- Clã
    {"bloco": "Clã", "nome": "geral", "ve": "todos", "escreve": "todos",
     "topico": "Conversa do dia."},
    {"bloco": "Clã", "nome": "ação", "ve": "Lutador", "escreve": "Lutador",
     "topico": "Venda, banco e disputa: quem coleta, quem defende, que horas."},
    {"bloco": "Clã", "nome": "caixa", "ve": "Lutador", "escreve": "Lutador",
     "topico": "Um acerto por mensagem, com print. 20% do clã, 80% de quem participou.",
     "texto": "caixa.md", "fixar": True},
    {"bloco": "Clã", "nome": "clipes", "ve": "todos", "escreve": "todos",
     "topico": "Jogada boa e vergonha alheia."},

    # --- Voz
    {"bloco": "Voz", "nome": "Resenha", "voz": True, "ve": "todos"},
    {"bloco": "Voz", "nome": "Reunião", "voz": True, "ve": "todos"},
    {"bloco": "Voz", "nome": "Trio 1", "voz": True, "ve": "Lutador", "limite": 3},
    {"bloco": "Voz", "nome": "Trio 2", "voz": True, "ve": "Lutador", "limite": 3},
    {"bloco": "Voz", "nome": "Trio 3", "voz": True, "ve": "Lutador", "limite": 3},
    {"bloco": "Voz", "nome": "Guerra", "voz": True, "ve": "Lutador", "limite": 12},

    # --- Liderança
    {"bloco": "Liderança", "nome": "liderança", "ve": "Oficial", "escreve": "Oficial",
     "topico": "Avisos dados, indicação de novato e treta em aberto."},
]
