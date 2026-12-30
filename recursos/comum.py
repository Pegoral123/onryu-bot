"""O que mais de um recurso usa: achar canal e cargo pelo nome, saber quem é da liderança, ler botão de mensagem."""
from montar import chave

LIDERANCA = ("Oficial", "Líder")


def achar(itens, nome):
    return next((i for i in itens if chave(i.name) == chave(nome)), None)


def cargos_de(membro):
    return {chave(cargo.name) for cargo in membro.roles}


def e_lideranca(membro):
    return (membro.guild_permissions.manage_guild
            or any(chave(nome) in cargos_de(membro) for nome in LIDERANCA))


def botoes(componentes):
    """Os custom_id de todos os botões, mesmo dentro de caixa."""
    for item in componentes:
        if getattr(item, "custom_id", None):
            yield item.custom_id
        yield from botoes(getattr(item, "children", []))


def tem_botao(mensagem, custom_id):
    return custom_id in botoes(mensagem.components)
