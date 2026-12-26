"""Bot du Lounge : installe le serveur (/installer) puis le fait tourner."""
import asyncio
import datetime as dt
import logging
import os
import random
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord import app_commands, ui
from discord.ext import tasks
from dotenv import load_dotenv

DOSSIER = Path(__file__).parent
PARIS = ZoneInfo("Europe/Paris")
AMBRE = 0xFFBE5C  # la lampe des bannières
log = logging.getLogger("nuitblanche")

# ---------------------------------------------------------------- réglages
# (nom du rôle, heures de vocal nécessaires, couleur), du plus facile au plus rare
NIVEAUX = [
    ("De passage", 2, 0x9AA3B8),
    ("Habitué", 10, 0x7DB3E8),
    ("Pilier", 30, 0x5FCB94),
    ("VIP", 75, 0xFFC04D),
    ("Légende", 150, 0xFF8A5B),
]

# (clé, catégorie, [(clé, nom, type)]) ; types : lecture, texte, vocal
PLAN = [
    ("cat_accueil", "Accueil", [
        ("bienvenue", "bienvenue", "lecture"),
        ("regles", "règles", "lecture"),
        ("roles", "tes-rôles", "lecture"),
        ("niveaux", "niveaux", "lecture"),
    ]),
    ("cat_infos", "Infos", [
        ("annonces", "annonces", "lecture"),
        ("giveaways", "giveaways", "lecture"),
        ("support", "support", "lecture"),
    ]),
    ("cat_chat", "Discussion", [
        ("general", "général", "texte"),
        ("presentation", "présente-toi", "texte"),
        ("memes", "memes", "texte"),
        ("commandes", "commandes", "texte"),
    ]),
    ("cat_passions", "Passions", [
        ("anime", "anime-manga", "texte"),
        ("jeux", "jeux-vidéo", "texte"),
        ("films", "films-séries", "texte"),
        ("sons", "vos-sons", "texte"),
    ]),
    ("cat_vocal", "Vocal", [
        ("creer", "+ Créer mon vocal", "vocal"),
        ("chill1", "Canapé 1", "vocal"),
        ("chill2", "Canapé 2", "vocal"),
        ("gaming", "Gaming", "vocal"),
        ("musique", "Musique", "vocal"),
        ("afk", "Endormis", "vocal"),
    ]),
    ("cat_staff", "Staff", [
        ("staff_chat", "staff", "texte"),
        ("alertes", "alertes", "texte"),
        ("journal", "journal", "texte"),
    ]),
]

# rôles à choisir soi-même : clé -> (titre, explication, choix max, [(clé, emoji, nom, couleur)])
CHOIX = {
    "couleur": ("Couleur", "Celle de ton pseudo.", 1, [
        ("violet", "💜", "Violet", 0xA99BFF), ("rose", "🩷", "Rose", 0xFF8FB8),
        ("rouge", "❤️", "Rouge", 0xFF6B6B), ("orange", "🧡", "Orange", 0xFF9F5A),
        ("jaune", "💛", "Jaune", 0xFFD25E), ("vert", "💚", "Vert", 0x6FD08C),
        ("bleu", "💙", "Bleu", 0x5FA8FF), ("glace", "🩵", "Turquoise", 0x5FD6DC),
        ("blanc", "🤍", "Blanc", 0xF2F0FA)]),
    "jeu": ("Jeux", "Pour trouver avec qui jouer.", 9, [
        ("valorant", "🎯", "Valorant", 0), ("fortnite", "🪂", "Fortnite", 0), ("minecraft", "⛏️", "Minecraft", 0),
        ("roblox", "🧱", "Roblox", 0), ("lol", "⚔️", "League of Legends", 0), ("fifa", "⚽", "EA FC", 0),
        ("gta", "🚗", "GTA", 0), ("genshin", "🍃", "Genshin", 0), ("petits", "🎲", "Petits jeux", 0)]),
    "passion": ("Passions", "Pour savoir de quoi te parler.", 6, [
        ("anime", "🌸", "Anime", 0), ("manga", "📚", "Manga", 0), ("musique", "🎧", "Musique", 0),
        ("films", "🍿", "Films et séries", 0), ("dessin", "🎨", "Dessin", 0), ("sport", "🏀", "Sport", 0)]),
    "notif": ("Notifications", "Tu ne reçois que ce que tu choisis.", 4, [
        ("soiree", "🔔", "Notif soirées", 0), ("giveaway", "🎁", "Notif giveaways", 0),
        ("question", "💭", "Notif question du jour", 0), ("annonce", "📢", "Notif annonces", 0)]),
}

# (titre, explication)
REGLES = [
    ("Respecte tout le monde", "Ni insultes, ni harcèlement, ni discrimination."),
    ("Reste correct", "Pas de contenu sexuel, choquant ou illégal."),
    ("Pas de pub", "Aucune invitation vers d'autres serveurs, même en message privé."),
    ("Protège la vie privée", "Ne partage jamais les infos de quelqu'un, ni les tiennes."),
    ("En vocal, pense aux autres", "Pas de cris, pas de soundboard en boucle."),
    ("Un problème ?", "Ouvre un ticket dans {support}."),
]

DISBOARD = 302050872383242240  # identifiant du bot Disboard
ATTENTE_BUMP = 2 * 3600
BUMP_REUSSI = ("bump done", "bump effectué", "image-bump")  # ce qui prouve qu'un bump a marché

# message de 22 h selon le jour (0 = lundi) ; les autres jours utilisent SOIR
SOIR = "Il est 22 h, le canapé est libre. Dites-nous ce que vous faites ce soir, les vocaux sont ouverts."
SOIREES = {
    0: "**Débat absurde du lundi**, à l'écrit. Donne un avis indéfendable et défends-le.",
    2: "**Mercredi jeux.** Dis à quoi tu joues et trouve quelqu'un pour ce soir.",
    4: "**Vendredi anime ou film.** Lance ton épisode et commente ici. Vous regardez quoi ?",
}

# vocaux avec le fondateur : jours (0 = lundi) et horaires
VOCAL_JOURS = (0, 1)
VOCAL_DEBUT = dt.time(12, 30, tzinfo=PARIS)
VOCAL_TEXTE = "Il est ouvert jusqu'à 16 h. Viens jouer ou juste écouter, même micro coupé."

QUESTIONS = [
    "Quel anime tu conseilles à quelqu'un qui n'en a jamais regardé ?",
    "T'es plutôt couche-tard ou lève-tôt ? Depuis quand ?",
    "C'est quoi le meilleur truc à manger à 3 h du mat ?",
    "Quel jeu t'a fait perdre le plus d'heures de ta vie ?",
    "La musique que t'écoutes en boucle en ce moment ?",
    "Un avis que personne ne partage avec toi ?",
    "Si tu pouvais avoir un pouvoir inutile, ce serait lequel ?",
    "Quel personnage fictif te ressemble le plus ?",
    "Le pire film que t'as regardé jusqu'au bout ?",
    "T'as une journée sans aucune obligation, tu fais quoi ?",
    "Ton plat préféré, et celui que tu ne mangeras jamais ?",
    "Quel pays tu veux voir au moins une fois ?",
    "La dernière chose qui t'a fait vraiment rire ?",
    "Quel jeu mériterait un remake ?",
    "Pain au chocolat ou chocolatine ? Justifie.",
    "Quel méchant avait raison au fond ?",
    "Un talent inutile que t'es fier d'avoir ?",
    "Ton opening d'anime préféré ?",
    "Tu gagnes 1 000 € ce soir, tu fais quoi en premier ?",
    "Quelle appli te prend le plus de temps ?",
    "Le jeu de ton enfance que tu relancerais direct ?",
    "Si ta vie était une série, elle s'appellerait comment ?",
    "Chat ou chien ? Mauvaise réponse = débat en voc.",
    "Le truc que tout le monde aime sauf toi ?",
    "Quel mot tu dis beaucoup trop souvent ?",
    "La meilleure série à regarder d'une traite ?",
    "Tu peux dîner avec un personnage d'anime, c'est qui ?",
    "Un truc que t'aimerais apprendre cette année ?",
    "Quel est ton snack de gaming officiel ?",
    "Si le serveur avait un animal mascotte, ce serait quoi ?",
]

FONDATEURS = 50  # les premiers membres reçoivent le rôle « Premiers arrivés »

PERMISSIONS = discord.Permissions(
    manage_guild=True, manage_roles=True, manage_channels=True, view_channel=True,
    send_messages=True, manage_messages=True, embed_links=True, read_message_history=True,
    mention_everyone=True, create_expressions=True, attach_files=True, create_private_threads=True, send_messages_in_threads=True,
    manage_threads=True, connect=True, speak=True, move_members=True, mute_members=True,
    kick_members=True, ban_members=True, moderate_members=True,
)
PERMS_ADMIN = discord.Permissions(PERMISSIONS.value & ~discord.Permissions(
    mention_everyone=True, create_expressions=True).value)
PERMS_ANIM = discord.Permissions(move_members=True, mute_members=True)
PERMS_STAFF = discord.Permissions(
    kick_members=True, moderate_members=True, manage_messages=True,
    manage_threads=True, move_members=True, mute_members=True,
)

# hiérarchie, du plus haut au plus bas : (clé, nom, couleur, permissions, affiché à part)
# couleur 0 = aucune : la personne garde alors la couleur qu'elle a choisie
GRADES = [
    ("role_owner", "Fondateur", 0xFFBE5C, discord.Permissions.none(), True),
    ("role_admin", "Admin", 0xFF6B6B, PERMS_ADMIN, True),
    ("role_modo", "Modérateur", 0x5FA8FF, PERMS_STAFF, True),
    ("role_anim", "Animateur", 0x5FCB94, PERMS_ANIM, True),
    ("role_staff", "Staff", 0, PERMS_STAFF, False),
    ("role_fondateur", "Premiers arrivés", 0, discord.Permissions.none(), False),
]
VERSION_DESIGN = 5
NOM_SERVEUR = "Le Lounge"


# ---------------------------------------------------------------- base de données
class Base:
    def __init__(self, chemin):
        self.c = sqlite3.connect(chemin, isolation_level=None)
        self.c.executescript(
            "CREATE TABLE IF NOT EXISTS ids(guild INT, cle TEXT, id INT, PRIMARY KEY(guild, cle));"
            "CREATE TABLE IF NOT EXISTS temps(guild INT, membre INT, minutes INT, PRIMARY KEY(guild, membre));"
            "CREATE TABLE IF NOT EXISTS vocs(id INT PRIMARY KEY);"
            "CREATE TABLE IF NOT EXISTS giveaways(message INT PRIMARY KEY, guild INT, salon INT, lot TEXT,"
            " gagnants INT, fin INT, fini INT DEFAULT 0);"
            "CREATE TABLE IF NOT EXISTS participants(message INT, membre INT, PRIMARY KEY(message, membre));"
            "CREATE TABLE IF NOT EXISTS bumps(guild INT PRIMARY KEY, salon INT, membre INT, quand INT);"
        )

    def id(self, guild, cle):
        r = self.c.execute("SELECT id FROM ids WHERE guild=? AND cle=?", (guild, cle)).fetchone()
        return r[0] if r else None

    def noter(self, guild, cle, id_):
        self.c.execute("REPLACE INTO ids VALUES(?,?,?)", (guild, cle, id_))

    def minutes(self, guild, membre):
        r = self.c.execute("SELECT minutes FROM temps WHERE guild=? AND membre=?", (guild, membre)).fetchone()
        return r[0] if r else 0

    def ajouter_minute(self, guild, membre):
        self.c.execute(
            "INSERT INTO temps VALUES(?,?,1) ON CONFLICT(guild, membre) DO UPDATE SET minutes=minutes+1",
            (guild, membre))
        return self.minutes(guild, membre)

    def top(self, guild, n=10):
        return self.c.execute(
            "SELECT membre, minutes FROM temps WHERE guild=? ORDER BY minutes DESC LIMIT ?", (guild, n)).fetchall()

    def vocs(self):
        return [r[0] for r in self.c.execute("SELECT id FROM vocs")]

    def ajouter_voc(self, id_):
        self.c.execute("INSERT OR IGNORE INTO vocs VALUES(?)", (id_,))

    def retirer_voc(self, id_):
        self.c.execute("DELETE FROM vocs WHERE id=?", (id_,))

    # giveaways
    def ajouter_giveaway(self, message, guild, salon, lot, gagnants, fin):
        self.c.execute("INSERT INTO giveaways VALUES(?,?,?,?,?,?,0)", (message, guild, salon, lot, gagnants, fin))

    def giveaway_ouvert(self, message, maintenant):
        return self.c.execute("SELECT 1 FROM giveaways WHERE message=? AND fini=0 AND fin>?",
                              (message, maintenant)).fetchone() is not None

    def giveaways_a_tirer(self, maintenant):
        return self.c.execute("SELECT message, guild, salon, lot, gagnants FROM giveaways "
                              "WHERE fini=0 AND fin<=?", (maintenant,)).fetchall()

    def finir_giveaway(self, message):
        self.c.execute("UPDATE giveaways SET fini=1 WHERE message=?", (message,))

    def basculer(self, message, membre):
        """Inscrit ou désinscrit ; renvoie True si la personne participe maintenant."""
        if self.c.execute("DELETE FROM participants WHERE message=? AND membre=?", (message, membre)).rowcount:
            return False
        self.c.execute("INSERT INTO participants VALUES(?,?)", (message, membre))
        return True

    def participants(self, message):
        return [r[0] for r in self.c.execute("SELECT membre FROM participants WHERE message=?", (message,))]

    # rappel Disboard
    def noter_bump(self, guild, salon, membre, quand):
        self.c.execute("REPLACE INTO bumps VALUES(?,?,?,?)", (guild, salon, membre, quand))

    def bump_en_attente(self, guild):
        return self.c.execute("SELECT 1 FROM bumps WHERE guild=?", (guild,)).fetchone() is not None

    def bumps_dus(self, maintenant):
        return self.c.execute("SELECT guild, salon, membre FROM bumps WHERE quand<=?", (maintenant,)).fetchall()

    def retirer_bump(self, guild):
        self.c.execute("DELETE FROM bumps WHERE guild=?", (guild,))


def niveau_pour(minutes):
    """Index du niveau atteint dans NIVEAUX, ou -1."""
    atteint = -1
    for i, (_, heures, _) in enumerate(NIVEAUX):
        if minutes >= heures * 60:
            atteint = i
    return atteint


def duree(minutes):
    return f"{minutes // 60} h {minutes % 60:02d}"


def compte_en_vocal(salon, afk):
    """Membres dont la minute compte : pas seuls, pas en sourdine casque, pas dans le salon AFK."""
    if salon == afk:
        return []
    actifs = [m for m in salon.members
              if not m.bot and m.voice and not (m.voice.self_deaf or m.voice.deaf)]
    return actifs if len(actifs) >= 2 else []


def bump_reussi(message):
    """Vrai si ce message de Disboard confirme un bump (texte ou image de l'encadré)."""
    morceaux = [message.content or ""]
    for e in message.embeds:
        morceaux += [e.title or "", e.description or "", e.image.url or ""]
    texte = " ".join(morceaux).lower()
    return any(preuve in texte for preuve in BUMP_REUSSI)


def premier_samedi(jour):
    return jour.weekday() == 5 and jour.day <= 7


def carte(*blocs, image=None, ping=None, accent=AMBRE):
    """Options d'envoi d'un panneau : bannière, puis blocs (textes ou composants) séparés par un trait.

    ping : rôle ou membre à prévenir ; les autres mentions du panneau ne notifient personne."""
    vue, cadre, options = ui.LayoutView(timeout=None), ui.Container(accent_colour=accent), {}
    chemin = DOSSIER / "images" / f"{image}.png"
    if image and chemin.exists():
        cadre.add_item(ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{image}.png")))
        options["file"] = discord.File(chemin, filename=f"{image}.png")
    for i, bloc in enumerate(blocs):
        if i:
            cadre.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))
        for element in bloc if isinstance(bloc, (list, tuple)) else [bloc]:
            cadre.add_item(ui.TextDisplay(element) if isinstance(element, str) else element)
    if ping:
        vue.add_item(ui.TextDisplay(ping.mention))
    vue.add_item(cadre)
    est_role = isinstance(ping, discord.Role)
    return {"view": vue, **options, "allowed_mentions": discord.AllowedMentions(
        everyone=False, roles=[ping] if est_role else False, users=[ping] if ping and not est_role else False)}


def jauge(fait, total, cases=12):
    pleines = min(cases, fait * cases // total)
    return "▰" * pleines + "▱" * (cases - pleines)


# ---------------------------------------------------------------- rôles à choisir
class MenuRoles(ui.Select):
    def __init__(self, cle):
        self.cle = cle
        titre, _, maxi, choix = CHOIX[cle]
        super().__init__(custom_id=f"nb:choix:{cle}", min_values=0, max_values=min(maxi, len(choix)),
                         placeholder="Choisis ta couleur" if maxi == 1 else f"Choisis tes {titre.lower()}",
                         options=[discord.SelectOption(label=n, value=k, emoji=e) for k, e, n, _ in choix])

    async def callback(self, inter: discord.Interaction):
        await inter.response.defer(ephemeral=True, thinking=True)
        roles = {k: inter.client.role(inter.guild, f"choix_{self.cle}_{k}") for k, *_ in CHOIX[self.cle][3]}
        voulus = [r for k, r in roles.items() if r and k in self.values]
        enlever = [r for r in roles.values() if r and r not in voulus and r in inter.user.roles]
        ajouter = [r for r in voulus if r not in inter.user.roles]
        try:
            if enlever:
                await inter.user.remove_roles(*enlever)
            if ajouter:
                await inter.user.add_roles(*ajouter)
        except discord.HTTPException:
            await inter.followup.send("Je n'ai pas réussi à changer tes rôles, préviens le staff.", ephemeral=True)
            return
        await inter.followup.send(
            "C'est fait : " + " ".join(r.mention for r in voulus) if voulus else "Rôles retirés.", ephemeral=True)


def boutons_permanents():
    """Tout ce qui doit encore répondre après un redémarrage du bot."""
    vue = ui.LayoutView(timeout=None)
    for element in (*map(MenuRoles, CHOIX), OuvrirTicket(), FermerTicket(), Participer()):
        vue.add_item(ui.ActionRow(element))
    return vue


# ---------------------------------------------------------------- tickets
class FermerTicket(ui.Button):
    def __init__(self):
        super().__init__(label="Fermer le ticket", style=discord.ButtonStyle.secondary, custom_id="nb:fermer")

    async def callback(self, inter: discord.Interaction):
        await inter.response.send_message("Ticket fermé, à bientôt.")
        await inter.channel.edit(archived=True, locked=True)


class OuvrirTicket(ui.Button):
    def __init__(self):
        super().__init__(label="Ouvrir un ticket", style=discord.ButtonStyle.primary, custom_id="nb:ouvrir")

    async def callback(self, inter: discord.Interaction):
        await inter.response.defer(ephemeral=True, thinking=True)
        nom = f"ticket-{inter.user.name}"[:90]
        for fil in inter.channel.threads:
            if fil.name == nom and not fil.archived:
                await inter.followup.send(f"Tu as déjà un ticket ouvert : {fil.mention}", ephemeral=True)
                return
        fil = await inter.channel.create_thread(
            name=nom, type=discord.ChannelType.private_thread, invitable=False)
        staff = inter.client.role(inter.guild, "role_staff")
        # message classique : ce sont ses mentions qui font entrer le membre et le staff dans le fil
        await fil.send(
            f"### Ticket de {inter.user.mention}\nExplique ton problème ici, "
            f"{staff.mention if staff else 'le staff'} te répond dès que possible.",
            view=ui.View(timeout=None).add_item(FermerTicket()),
            allowed_mentions=discord.AllowedMentions(users=True, roles=True))
        await inter.followup.send(f"Ton ticket est ouvert : {fil.mention}", ephemeral=True)


# ---------------------------------------------------------------- giveaways
class Participer(ui.Button):
    def __init__(self):
        super().__init__(label="Participer", style=discord.ButtonStyle.primary, custom_id="nb:participer")

    async def callback(self, inter: discord.Interaction):
        base, message = inter.client.base, inter.message.id
        if not base.giveaway_ouvert(message, int(time.time())):
            await inter.response.send_message("Ce giveaway est terminé.", ephemeral=True)
            return
        dedans = base.basculer(message, inter.user.id)
        await inter.response.send_message(
            "Tu participes, bonne chance ! Reclique pour te retirer." if dedans else "Tu ne participes plus.",
            ephemeral=True)


# ---------------------------------------------------------------- bot
class NuitBlanche(discord.Client):
    def __init__(self, chemin_base=DOSSIER / "nuitblanche.db"):
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions(
            everyone=False, roles=False, users=True))
        self.base = Base(chemin_base)
        self.tree = app_commands.CommandTree(self)
        self.pret = False

    # --- raccourcis
    def salon(self, guild, cle):
        id_ = self.base.id(guild.id, cle)
        return guild.get_channel(id_) if id_ else None

    def role(self, guild, cle):
        id_ = self.base.id(guild.id, cle)
        return guild.get_role(id_) if id_ else None

    # --- démarrage
    async def setup_hook(self):
        self.add_view(boutons_permanents())

    async def on_ready(self):
        if self.pret:
            return
        self.pret = True
        # les tâches d'abord : rien de ce qui suit ne doit pouvoir les empêcher de tourner
        for tache in (self.chaque_minute, self.chaque_soir, self.annonce_mensuelle,
                      self.question_du_jour, self.vocal_du_midi, self.echeances):
            tache.start()
        for guild in self.guilds:
            await self.brancher(guild)
        for id_ in self.base.vocs():
            salon = self.get_channel(id_)
            if salon is None:
                self.base.retirer_voc(id_)
            elif not salon.members:
                await self.supprimer_voc(salon)
        if not self.lit_disboard():
            log.warning("rappel /bump imprécis : active « Message Content Intent » dans l'onglet Bot du portail "
                        "Discord, puis redémarre le bot.")
        print(f"\nConnecté : {self.user}")
        print("Lien pour inviter le bot :")
        print(discord.utils.oauth_url(self.user.id, permissions=PERMISSIONS,
                                      scopes=("bot", "applications.commands")))
        print("\nSur ton serveur, tape /installer\n")

    async def on_guild_join(self, guild):
        await self.brancher(guild)

    async def brancher(self, guild):
        self.tree.copy_global_to(guild=guild)
        try:
            await self.tree.sync(guild=guild)
        except Exception as e:  # le reste du bot doit démarrer quand même
            log.warning("commandes non mises à jour sur %s : %s", guild, e)

    # --- installation (relançable : recrée ce qui manque, remet les noms du plan)
    async def garantir_role(self, guild, existants, cle, nom, couleur, perms=None, separe=False):
        """Crée le rôle, ou remet son nom (et son style si le design a changé) ; renvoie le rôle."""
        role = existants.get(self.base.id(guild.id, cle))
        if role is None:
            role = await guild.create_role(name=nom, color=couleur, hoist=separe,
                                           permissions=perms or discord.Permissions.none())
            self.base.noter(guild.id, cle, role.id)
            return role
        modifs = {"name": nom} if role.name != nom else {}
        if self.base.id(guild.id, "design") != VERSION_DESIGN:
            if role.color.value != couleur:
                modifs["color"] = couleur
            if role.hoist != separe:
                modifs["hoist"] = separe
        if modifs:
            await role.edit(**modifs)
        return role

    async def installer_roles(self, guild):
        existants = {r.id: r for r in await guild.fetch_roles()}
        ordre = []
        for cle, nom, couleur, perms, separe in GRADES:
            ordre.append(await self.garantir_role(guild, existants, cle, nom, couleur, perms, separe))
        for k, _, nom, couleur in CHOIX["couleur"][3]:
            ordre.append(await self.garantir_role(guild, existants, f"choix_couleur_{k}", nom, couleur))
        for i in reversed(range(len(NIVEAUX))):
            nom, _, couleur = NIVEAUX[i]
            ordre.append(await self.garantir_role(guild, existants, f"niveau_{i}", nom, couleur))
        for cle in ("jeu", "passion", "notif"):
            for k, _, nom, _ in CHOIX[cle][3]:
                ordre.append(await self.garantir_role(guild, existants, f"choix_{cle}_{k}", nom, 0))

        # range tout sous le rôle du bot (il ne peut pas toucher ce qui est au-dessus)
        frais = await guild.fetch_roles()
        miens = {r.id for r in guild.me.roles}
        plafond = max(r.position for r in frais if r.id in miens)
        dessous = sorted((r for r in frais if 0 < r.position < plafond), key=lambda r: r.position)
        rang = {r.id: -i for i, r in enumerate(ordre)}
        ranges = [r for r in dessous if r.id not in rang] + sorted(
            (r for r in dessous if r.id in rang), key=lambda r: rang[r.id])
        if len([r for r in ranges if r.id in rang]) < len(ordre):
            return ["monte mon rôle tout en haut (paramètres > rôles), puis relance /installer."], ordre
        # on réutilise les places existantes : jamais plus haut que le rôle du bot, et seuls les rôles déplacés partent
        places = [r.position for r in dessous]
        if len(set(places)) < len(places):  # plusieurs rôles à la même place : on renumérote
            places = range(1, len(places) + 1)
        deplaces = {r: place for r, place in zip(ranges, places) if r.position != place}
        if deplaces and [r.id for r in ranges] != [r.id for r in dessous]:
            try:
                await guild.edit_role_positions(deplaces)
            except discord.HTTPException as e:  # l'ordre est un confort : l'installation continue
                log.warning("ordre des rôles : %s | bot à la place %s | demandé : %s", e, plafond,
                            ", ".join(f"{r.name} {r.position}>{place}" for r, place in deplaces.items()))
                return ["je n'ai pas pu ranger l'ordre des rôles, le reste est installé."], ordre
        return [], ordre

    async def installer_emojis(self, guild):
        presents = {e.name for e in guild.emojis}
        for f in sorted((DOSSIER / "emojis").glob("nb_*.png")):
            if f.stem not in presents:
                await guild.create_custom_emoji(name=f.stem, image=f.read_bytes())

    def emoji(self, guild, nom):
        return next((str(e) for e in guild.emojis if e.name == f"nb_{nom}"), "🌙")

    async def installer(self, guild):
        notes = []
        icone = DOSSIER / "logo.png"
        if guild.icon is None and icone.exists():
            await guild.edit(icon=icone.read_bytes())
        await guild.edit(
            name=NOM_SERVEUR,
            verification_level=discord.VerificationLevel.medium,
            default_notifications=discord.NotificationLevel.only_mentions,
            explicit_content_filter=discord.ContentFilter.all_members)

        ajouts, roles = await self.installer_roles(guild)
        notes += ajouts
        grades = {cle: role for (cle, *_), role in zip(GRADES, roles)}
        staff = grades["role_staff"]
        if guild.owner:
            try:
                await guild.owner.add_roles(grades["role_owner"], staff)
            except discord.HTTPException as e:
                log.warning("rôle du propriétaire : %s", e)
                notes.append("je n'ai pas pu te donner tes rôles : ajoute-toi « Fondateur » et « Staff ».")

        # les premiers membres déjà là reçoivent aussi le rôle fondateur
        humains = sorted((m for m in guild.members if not m.bot), key=lambda m: m.joined_at or discord.utils.utcnow())
        for m in humains[:FONDATEURS]:
            if m != guild.owner and grades["role_fondateur"] not in m.roles:
                try:
                    await m.add_roles(grades["role_fondateur"])
                except discord.HTTPException as e:
                    log.warning("rôle fondateur : %s", e)

        tous, moi = guild.default_role, guild.me
        ecrire = discord.PermissionOverwrite(view_channel=True, send_messages=True, connect=True)
        prive = {tous: discord.PermissionOverwrite(view_channel=False), staff: ecrire, moi: ecrire}
        lecture = {tous: discord.PermissionOverwrite(send_messages=False, create_public_threads=False,
                                                     create_private_threads=False,
                                                     send_messages_in_threads=True),
                   moi: discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                    create_private_threads=True)}
        salons, places = {}, []
        for rang_cat, (cle_cat, nom_cat, contenu) in enumerate(PLAN):
            cat = self.salon(guild, cle_cat)
            if cat is None:
                cat = await guild.create_category(nom_cat, overwrites=prive if cle_cat == "cat_staff" else {})
                self.base.noter(guild.id, cle_cat, cat.id)
            elif cat.name != nom_cat:
                await cat.edit(name=nom_cat)
            places.append({"id": cat.id, "position": rang_cat})
            for rang, (cle, nom, genre) in enumerate(contenu):
                s = self.salon(guild, cle)
                if s is None:
                    if genre == "vocal":
                        s = await cat.create_voice_channel(nom)
                    elif genre == "lecture":
                        s = await cat.create_text_channel(nom, overwrites=lecture)
                    else:
                        s = await cat.create_text_channel(nom)
                    self.base.noter(guild.id, cle, s.id)
                else:
                    modifs = {}
                    if s.name != nom:
                        modifs["name"] = nom
                    if s.category_id != cat.id:
                        modifs["category"] = cat
                    if modifs:
                        await s.edit(**modifs)
                salons[cle] = s
                places.append({"id": s.id, "position": rang})
        try:
            await self.http.bulk_channel_update(guild.id, places)
        except discord.HTTPException as e:
            log.warning("ordre des salons : %s", e)
            notes.append("je n'ai pas pu ranger l'ordre des salons.")
        await guild.edit(afk_channel=salons["afk"], afk_timeout=900)

        try:
            await self.installer_emojis(guild)
        except discord.HTTPException as e:
            log.warning("emojis : %s", e)
            notes.append("il me manque la permission « Créer des expressions » pour les emojis : "
                         "active-la sur mon rôle, puis relance /installer.")

        if self.base.id(guild.id, "design") != VERSION_DESIGN:
            await self.poser_panneaux(guild, salons)
            self.base.noter(guild.id, "design", VERSION_DESIGN)
        try:
            await self.installer_automod(guild)
        except discord.HTTPException as e:
            log.warning("AutoMod : %s", e)
            notes.append("les filtres AutoMod n'ont pas pu être créés, ajoute-les dans les paramètres du serveur.")
        return notes

    async def poser_panneaux(self, guild, salons):
        """Remplace les anciens messages fixes du bot par les nouveaux."""
        for cle in ("regles", "roles", "niveaux", "support", "commandes"):
            async for m in salons[cle].history(limit=50):
                if m.author.id == self.user.id and (m.embeds or m.components):
                    await m.delete()
        support = salons["support"].mention
        await salons["regles"].send(**carte(
            "\n".join(f"### {i}. {titre}\n{texte.format(support=support)}" for i, (titre, texte) in enumerate(REGLES, 1)),
            "-# Il faut avoir l'âge minimum exigé par Discord pour être ici.", image="regles"))

        sections = []
        for cle, (titre, texte, _, choix) in CHOIX.items():
            if cle == "couleur":  # les mentions montrent la vraie teinte
                teintes = [self.role(guild, f"choix_couleur_{k}") for k, *_ in choix]
                texte += "\n" + " ".join(r.mention for r in teintes if r)
            sections.append([f"### {titre}\n{texte}", ui.ActionRow(MenuRoles(cle))])
        await salons["roles"].send(**carte(*sections, image="roles"))

        paliers = []
        for i, (nom, heures, _) in reversed(list(enumerate(NIVEAUX))):
            role = self.role(guild, f"niveau_{i}")
            paliers.append(f"{role.mention if role else nom}  **{heures} h**")
        await salons["niveaux"].send(**carte(
            "Plus tu passes de temps en vocal, plus tu montes.", "\n".join(paliers),
            "Ton temps compte dès que vous êtes deux en vocal, casque allumé.\n"
            f"Tape `/niveau` ou `/top` dans {salons['commandes'].mention}.", image="niveaux"))
        await salons["support"].send(**carte([
            "Un problème, une question, un membre qui dérange ?\nSeuls toi et le staff voyez le ticket.",
            ui.ActionRow(OuvrirTicket())], image="support"))

    async def installer_automod(self, guild):
        existantes = {r.name for r in await guild.fetch_automod_rules()}
        alerte = discord.AutoModRuleAction(channel_id=self.base.id(guild.id, "alertes"))
        bloque = discord.AutoModRuleAction(custom_message="Message bloqué par les règles du serveur.")
        T = discord.AutoModTrigger
        regles = {
            "nb : pub": T(type=discord.AutoModRuleTriggerType.keyword,
                          keyword_filter=["*discord.gg/*", "*discord.com/invite/*", "*discordapp.com/invite/*"]),
            "nb : spam": T(type=discord.AutoModRuleTriggerType.spam),
            "nb : mentions": T(type=discord.AutoModRuleTriggerType.mention_spam, mention_limit=6),
            "nb : insultes": T(type=discord.AutoModRuleTriggerType.keyword_preset,
                               presets=discord.AutoModPresets(slurs=True, sexual_content=True)),
        }
        staff = self.role(guild, "role_staff")
        for nom, declencheur in regles.items():
            if nom not in existantes:
                await guild.create_automod_rule(
                    name=nom, event_type=discord.AutoModRuleEventType.message_send,
                    trigger=declencheur, actions=[bloque, alerte], enabled=True,
                    exempt_roles=[staff] if staff else [])

    # --- accueil
    async def on_member_join(self, membre):
        guild = membre.guild
        if membre.bot:
            return
        n, bonus = sum(not m.bot for m in guild.members), ""
        id_fondateur = self.base.id(guild.id, "role_fondateur")
        if n <= FONDATEURS and id_fondateur:
            try:
                await membre.add_roles(discord.Object(id_fondateur))
                bonus = f"\nTu es parmi les {FONDATEURS} premiers : tu reçois le rôle **Premiers arrivés**."
            except discord.HTTPException as e:
                log.warning("rôle fondateur : %s", e)
        bienvenue = self.salon(guild, "bienvenue")
        if bienvenue:
            liens = {c: self.salon(guild, c) for c in ("regles", "roles", "presentation")}
            etapes = "\n".join(f"{t} {liens[c].mention}" for c, t in (
                ("regles", "Lis"), ("roles", "Choisis"), ("presentation", "Passe dire bonsoir dans")) if liens[c])
            await bienvenue.send(**carte(
                ui.Section(f"## Salut {membre.mention}\nTu es notre membre n° **{n}**.{bonus}",
                           accessory=ui.Thumbnail(membre.display_avatar.url)),
                *([etapes] if etapes else []), image="bienvenue", ping=membre))
        general = self.salon(guild, "general")
        if general:
            await general.send(f"{self.emoji(guild, 'content')} {membre.mention} vient d'arriver, "
                               "faites-lui une place ! Plutôt anime ou jeux ?")
        await self.noter_journal(guild, f"📥 {membre} est arrivé ({n} membres)")

    async def on_member_remove(self, membre):
        await self.noter_journal(membre.guild, f"📤 {membre} est parti")

    async def noter_journal(self, guild, texte):
        salon = self.salon(guild, "journal")
        if salon:
            await salon.send(texte)

    # --- vocaux à la demande
    async def on_voice_state_update(self, membre, avant, apres):
        if avant.channel == apres.channel:
            return
        creer = self.salon(membre.guild, "creer")
        if apres.channel is not None and apres.channel == creer:
            droits = dict(creer.category.overwrites) if creer.category else {}
            droits[membre] = discord.PermissionOverwrite(manage_channels=True, connect=True, view_channel=True)
            salon = await membre.guild.create_voice_channel(
                f"Chez {membre.display_name}"[:100], category=creer.category, overwrites=droits)
            self.base.ajouter_voc(salon.id)
            try:
                await membre.move_to(salon)
            except discord.HTTPException:  # parti entre-temps
                await self.supprimer_voc(salon)
        if avant.channel is not None and avant.channel.id in self.base.vocs() and not avant.channel.members:
            await self.supprimer_voc(avant.channel)

    async def supprimer_voc(self, salon):
        try:
            await salon.delete()
        except discord.NotFound:
            pass
        except Exception as e:  # gardé en base : nouvel essai au prochain démarrage
            log.warning("vocal non supprimé : %s", e)
            return
        self.base.retirer_voc(salon.id)

    # --- temps de vocal et rôles
    @tasks.loop(minutes=1)
    async def chaque_minute(self):
        for guild in self.guilds:
            for salon in guild.voice_channels:
                for membre in compte_en_vocal(salon, guild.afk_channel):
                    try:
                        minutes = self.base.ajouter_minute(guild.id, membre.id)
                        await self.mettre_a_jour_role(membre, minutes)
                    except Exception as e:  # une erreur ne doit jamais arrêter le comptage
                        log.warning("temps vocal de %s : %s", membre, e)

    async def mettre_a_jour_role(self, membre, minutes):
        n = niveau_pour(minutes)
        if n < 0:
            return
        roles = [self.role(membre.guild, f"niveau_{i}") for i in range(len(NIVEAUX))]
        voulu = roles[n]
        if voulu is None or voulu in membre.roles:
            return
        anciens = [r for r in roles if r and r != voulu and r in membre.roles]
        if anciens:
            await membre.remove_roles(*anciens)
        await membre.add_roles(voulu)
        salon = self.salon(membre.guild, "commandes")
        if salon:
            await salon.send(**carte(
                ui.Section(f"### {membre.mention} passe {voulu.mention}\n{duree(minutes)} de vocal",
                           accessory=ui.Thumbnail(membre.display_avatar.url)),
                ping=membre, accent=NIVEAUX[n][2]))

    # --- messages programmés (heure de Paris)
    @tasks.loop(time=dt.time(22, 0, tzinfo=PARIS))
    async def chaque_soir(self):
        await self.diffuser("general", "soiree",
                            SOIREES.get(dt.datetime.now(PARIS).weekday(), SOIR), image="soiree")

    @tasks.loop(time=VOCAL_DEBUT)
    async def vocal_du_midi(self):
        if dt.datetime.now(PARIS).weekday() in VOCAL_JOURS:
            await self.diffuser("general", "soiree", f"## Vocal du midi\n{VOCAL_TEXTE}")

    @tasks.loop(time=dt.time(18, 30, tzinfo=PARIS))
    async def question_du_jour(self):
        n = dt.datetime.now(PARIS).date().toordinal() % len(QUESTIONS)
        await self.diffuser("general", "question", f"-# Question du jour\n## {QUESTIONS[n]}")

    @tasks.loop(time=dt.time(18, 0, tzinfo=PARIS))
    async def annonce_mensuelle(self):
        if premier_samedi(dt.datetime.now(PARIS).date()):
            await self.diffuser("annonces", "annonce", (
                "## La grande soirée du mois\nJeux, films et discussions toute la soirée. "
                "Les vocaux sont ouverts, rendez-vous à 22 h."), image="soiree")

    # --- giveaways et rappel Disboard
    def lit_disboard(self):
        """Vrai si « Message Content Intent » est activé dans le portail Discord."""
        flags = self.application.flags
        return flags.gateway_message_content or flags.gateway_message_content_limited

    async def on_message(self, message):
        if not message.guild or message.author.id != DISBOARD:
            return
        guild, salon, quand = message.guild, message.channel, int(time.time()) + ATTENTE_BUMP
        if self.lit_disboard():
            # relu par l'API : le contenu y dépend du portail seul, donc rien à demander à la connexion
            for _ in range(4):
                try:
                    message = await salon.fetch_message(message.id)
                except discord.HTTPException as e:
                    log.warning("réponse de Disboard illisible : %s", e)
                    return
                if message.content or message.embeds:
                    break
                await asyncio.sleep(3)  # Disboard « réfléchit » encore
            if not bump_reussi(message):
                log.info("réponse de Disboard ignorée : %s", " ".join(
                    [message.content or "", *(e.description or "" for e in message.embeds)])[:200])
                return
        elif self.base.bump_en_attente(guild.id):
            return  # sans lire la réponse, on garde le premier rappel
        meta = message.interaction_metadata
        self.base.noter_bump(guild.id, salon.id, meta.user.id if meta else 0, quand)

    @tasks.loop(seconds=30)
    async def echeances(self):
        try:
            await self.traiter_echeances(int(time.time()))
        except Exception as e:  # nouvel essai dans 30 secondes
            log.warning("giveaways et rappels : %s", e)

    async def traiter_echeances(self, maintenant):
        for ligne in self.base.giveaways_a_tirer(maintenant):
            try:
                await self.tirer(*ligne)
            except discord.HTTPException as e:
                log.warning("giveaway : %s", e)
        for guild, salon_id, membre in self.base.bumps_dus(maintenant):
            self.base.retirer_bump(guild)
            salon = self.get_channel(salon_id)
            if salon:
                qui = f"<@{membre}> " if membre else ""
                try:
                    await salon.send(f"📈 {qui}on peut remonter le serveur : tape `/bump`")
                except discord.HTTPException as e:
                    log.warning("rappel bump : %s", e)

    async def tirer(self, message, guild_id, salon_id, lot, gagnants):
        self.base.finir_giveaway(message)  # d'abord, pour ne jamais tirer deux fois
        guild, salon = self.get_guild(guild_id), self.get_channel(salon_id)
        if guild is None or salon is None:
            return
        presents = [i for i in self.base.participants(message) if guild.get_member(i)]
        elus = random.SystemRandom().sample(presents, min(gagnants, len(presents)))
        if elus:
            noms = ", ".join(f"<@{i}>" for i in elus)
            await salon.send(f"🎉 {noms} gagne{'nt' if len(elus) > 1 else ''} **{lot}** ! "
                             "Ouvre un ticket pour récupérer ton lot.")
        else:
            await salon.send(f"Personne n'a participé pour **{lot}**, pas de gagnant cette fois.")

    async def diffuser(self, cle, notif, texte, image=None):
        for guild in self.guilds:
            salon = self.salon(guild, cle)
            if salon:
                try:
                    await salon.send(**carte(texte, image=image, ping=self.role(guild, f"choix_notif_{notif}")))
                except discord.HTTPException as e:
                    log.warning("message programmé : %s", e)


def ajouter_commandes(bot):
    @bot.tree.command(name="installer", description="Crée les salons, les rôles et les filtres du serveur")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def installer(inter: discord.Interaction):
        await inter.response.defer(ephemeral=True, thinking=True)
        try:
            notes = await bot.installer(inter.guild)
        except discord.Forbidden:
            await inter.followup.send(
                "Il me manque des permissions : réinvite-moi avec le lien affiché dans la fenêtre du bot.",
                ephemeral=True)
            return
        except discord.HTTPException as e:
            log.exception("installation interrompue")
            await inter.followup.send(f"L'installation s'est arrêtée, Discord a refusé une étape : {e}", ephemeral=True)
            return
        await inter.followup.send("\n".join(["✅ serveur installé.", *notes]), ephemeral=True)

    @bot.tree.command(name="giveaway", description="Lance un giveaway, le tirage est automatique")
    @app_commands.describe(lot="ce qu'on gagne", heures="durée en heures", gagnants="nombre de gagnants")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def giveaway(inter: discord.Interaction, lot: app_commands.Range[str, 1, 200],
                       heures: app_commands.Range[int, 1, 720], gagnants: app_commands.Range[int, 1, 20] = 1):
        salon = bot.salon(inter.guild, "giveaways")
        if salon is None:
            await inter.response.send_message("Le salon giveaways n'existe plus : relance /installer.", ephemeral=True)
            return
        await inter.response.defer(ephemeral=True, thinking=True)
        fin = int(time.time()) + heures * 3600
        message = await salon.send(**carte(
            [f"## {lot}\nTirage <t:{fin}:R>, {gagnants} gagnant{'s' if gagnants > 1 else ''}.",
             ui.ActionRow(Participer())],
            image="giveaway", ping=bot.role(inter.guild, "choix_notif_giveaway")))
        bot.base.ajouter_giveaway(message.id, inter.guild_id, salon.id, lot, gagnants, fin)
        await inter.followup.send(f"Giveaway lancé dans {salon.mention}", ephemeral=True)

    @bot.tree.command(name="annonce", description="Publie une annonce propre dans le salon annonces")
    @app_commands.describe(titre="le titre", texte="le texte, avec \\n pour aller à la ligne")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def annonce(inter: discord.Interaction, titre: app_commands.Range[str, 1, 200],
                      texte: app_commands.Range[str, 1, 3000]):
        salon = bot.salon(inter.guild, "annonces")
        if salon is None:
            await inter.response.send_message("Le salon annonces n'existe plus : relance /installer.", ephemeral=True)
            return
        await inter.response.defer(ephemeral=True, thinking=True)
        await salon.send(**carte(f"## {titre}\n" + texte.replace("\\n", "\n"),
                                 ping=bot.role(inter.guild, "choix_notif_annonce")))
        await inter.followup.send(f"Annonce publiée dans {salon.mention}", ephemeral=True)

    @bot.tree.command(name="niveau", description="Ton temps de vocal et ton prochain rôle")
    @app_commands.guild_only()
    async def niveau(inter: discord.Interaction):
        m = bot.base.minutes(inter.guild_id, inter.user.id)
        n = niveau_pour(m)
        actuel = bot.role(inter.guild, f"niveau_{n}") if n >= 0 else None
        blocs = [f"## {duree(m)} en vocal" + (f"\nTon niveau : {actuel.mention}" if actuel else "")]
        if n + 1 < len(NIVEAUX):
            nom, heures, _ = NIVEAUX[n + 1]
            blocs.append(f"{jauge(m, heures * 60)}\nPlus que {duree(heures * 60 - m)} pour passer **{nom}**.")
        await inter.response.send_message(**carte(*blocs, accent=NIVEAUX[n][2] if n >= 0 else AMBRE), ephemeral=True)

    @bot.tree.command(name="top", description="Le classement des plus actifs en vocal")
    @app_commands.guild_only()
    async def top(inter: discord.Interaction):
        lignes = [f"{i}. <@{id_}>  **{duree(m)}**" for i, (id_, m) in enumerate(bot.base.top(inter.guild_id), 1)]
        await inter.response.send_message(**carte("## Le top vocal", "\n".join(lignes) or "Personne pour l'instant."))


def main():
    load_dotenv(DOSSIER / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("Colle le token de ton bot dans le fichier .env, après DISCORD_TOKEN=")
    bot = NuitBlanche()
    ajouter_commandes(bot)
    try:
        bot.run(token, root_logger=True)
    except discord.LoginFailure:
        raise SystemExit("Token refusé : vérifie le fichier .env.")
    except discord.PrivilegedIntentsRequired:
        raise SystemExit("Active « Server Members Intent » dans l'onglet Bot du portail Discord.")


if __name__ == "__main__":
    main()
