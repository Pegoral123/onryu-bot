"""Meus avisos: cada um marca do que quer ser chamado, e o bot só chama quem marcou.

Cada aviso é um cargo com o mesmo nome, sem permissão nenhuma. Quem cria os cargos é o onryu.bat.
"""
import discord
from discord import ui

from montar import chave
from recursos.comum import achar, cargos_de

AVISOS = {  # o nome do cargo e o que aparece embaixo dele no formulário
    "Bora": "Alguém quer jogar e falta gente pro trio.",
    "SOS": "Tão atacando a base de alguém. Online eu já te chamo; marcando, chamo até offline.",
    "Wipe": "Um dia antes e na hora.",
    "Atualização": "Saiu patch do jogo.",
}


def chamando(servidor, *cargos, online=False, texto=""):
    """O que pôr no send() pra chamar esses cargos, e mais ninguém. Cargo que não existe ou tá vazio fica de fora.

    online: chama também todo mundo que tá online e vê o canal. texto: o que vai depois dos nomes.
    """
    achados = [cargo for nome in cargos if (cargo := achar(servidor.roles, nome)) and cargo.members]
    chamados = (["@here"] if online else []) + [cargo.mention for cargo in achados]
    return {"content": " ".join([*chamados, texto]).strip() or None,
            "allowed_mentions": discord.AllowedMentions(everyone=online, roles=achados)}


class MeusAvisos(ui.Modal, title="Meus avisos"):
    def __init__(self, membro):
        super().__init__()
        tem = cargos_de(membro)
        self.marcados = ui.CheckboxGroup(required=False, min_values=0, options=[
            discord.CheckboxGroupOption(label=aviso, description=quando, default=chave(aviso) in tem)
            for aviso, quando in AVISOS.items()])
        self.add_item(ui.Label(text="Do que você quer ser chamado", component=self.marcados))

    async def on_submit(self, interacao):
        await interacao.response.defer(ephemeral=True, thinking=True)
        membro, querem = interacao.user, self.marcados.values
        cargos = {aviso: achar(interacao.guild.roles, aviso) for aviso in AVISOS}
        if None in cargos.values():
            await interacao.followup.send("Falta criar os cargos dos avisos no servidor. Quem cuida do bot abre o "
                                          "onryu.bat, que ele cria.", ephemeral=True)
            return
        try:
            await membro.add_roles(*(c for a, c in cargos.items() if a in querem and c not in membro.roles),
                                   reason="Meus avisos")
            await membro.remove_roles(*(c for a, c in cargos.items() if a not in querem and c in membro.roles),
                                      reason="Meus avisos")
        except discord.Forbidden:
            await interacao.followup.send("O Discord não deixou. O cargo do bot tem que ficar acima dos cargos com "
                                          "🔔, em Configurações do servidor > Cargos.", ephemeral=True)
            return
        await interacao.followup.send(f"Pronto, te chamo pra: {', '.join(a for a in AVISOS if a in querem)}."
                                      if querem else "Pronto, não te chamo pra nada disso.", ephemeral=True)


async def escolher(interacao):
    await interacao.response.send_modal(MeusAvisos(interacao.user))
