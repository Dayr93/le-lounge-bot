"""Bot du Lounge : installe le serveur (/installer) puis le fait tourner."""
import asyncio
import datetime as dt
import logging
import os
import random
import re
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

# (clé, catégorie, [(clé, nom, type)]) ; types : lecture, texte, vocal, suivi (seul le bot y écrit)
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
        ("boosts", "boosts", "lecture"),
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
    ]),
    ("cat_modo", "Modération", [
        ("modo_commandes", "commandes-modo", "texte"),
        ("signalements", "signalements", "suivi"),
        ("sanctions", "sanctions", "suivi"),
        ("alertes", "alertes", "suivi"),
        ("messages", "messages", "suivi"),
        ("journal", "journal", "suivi"),
    ]),
]
SUJETS = {  # description affichée en haut du salon, si elle est vide
    "general": "On parle de tout. Sois sympa, et passe en vocal quand tu veux.",
    "presentation": "Ton prénom ou pseudo, ce que tu aimes, à quoi tu joues. Pas d'infos personnelles.",
    "memes": "Tes memes, sans contenu choquant.",
    "commandes": "Tape /niveau, /top, /inviter ou /mon-role ici.",
    "anime": "Anime et manga. Cache les spoilers entre deux doubles barres : ||comme ça||.",
    "jeux": "Trouve avec qui jouer : dis le jeu, la plateforme et l'heure.",
    "films": "Films et séries. Cache les spoilers entre deux doubles barres : ||comme ça||.",
    "sons": "Partage ce que tu écoutes, ou ce que tu crées.",
}
LENTEUR = {"memes": 5, "sons": 10, "presentation": 30}  # secondes entre deux messages, contre le spam
PRIVEES = ("cat_staff", "cat_modo")  # catégories visibles seulement par l'équipe
EQUIPE = ("role_admin", "role_modo", "role_staff")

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

# avertissements en cours -> sourdine automatique, en minutes ; un avertissement compte pendant MEMOIRE jours
PALIERS_AVERTISSEMENTS = {3: 60, 5: 1440}
MEMOIRE_AVERTISSEMENTS = 30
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

PALIERS_MEMBRES = (10, 25, 50, 75, 100, 150, 200, 300, 500)  # fêtés une seule fois
OBJECTIF = 100
# pas de récompense pour les invitations : les règles de Discord l'interdisent
BOOSTS = (2, 7, 14)  # boosts nécessaires pour les niveaux 1, 2 et 3 du serveur
NOMS_RESERVES = re.compile(r"admin|mod[oeé]|staff|fondat|owner|anim|bot|discord|everyone|here", re.I)

FONDATEURS = 50  # les premiers membres reçoivent le rôle « Premiers arrivés »

PERMISSIONS = discord.Permissions(
    manage_guild=True, manage_roles=True, manage_channels=True, view_channel=True,
    send_messages=True, manage_messages=True, embed_links=True, read_message_history=True,
    mention_everyone=True, create_expressions=True, attach_files=True, create_private_threads=True, send_messages_in_threads=True,
    manage_threads=True, connect=True, speak=True, move_members=True, mute_members=True,
    kick_members=True, ban_members=True, moderate_members=True, create_instant_invite=True, view_audit_log=True,
    manage_events=True, create_events=True, manage_nicknames=True, priority_speaker=True, add_reactions=True,
)
PERMS_ADMIN = discord.Permissions(PERMISSIONS.value & ~discord.Permissions(
    mention_everyone=True, create_expressions=True).value)
PERMS_ANIM = discord.Permissions(
    move_members=True, mute_members=True, priority_speaker=True, manage_events=True, create_events=True)
PERMS_STAFF = discord.Permissions(
    kick_members=True, moderate_members=True, manage_messages=True,
    manage_threads=True, move_members=True, mute_members=True, manage_nicknames=True, view_audit_log=True,
)
# tout ce qu'un membre ordinaire a le droit de faire ; le reste est retiré à @everyone
PERMS_MEMBRE = discord.Permissions(
    view_channel=True, create_instant_invite=True, change_nickname=True, send_messages=True,
    send_messages_in_threads=True, create_public_threads=True, embed_links=True, attach_files=True,
    add_reactions=True, use_external_emojis=True, use_external_stickers=True, read_message_history=True,
    use_application_commands=True, send_voice_messages=True, send_polls=True, connect=True, speak=True,
    stream=True, use_voice_activation=True, use_soundboard=True, use_embedded_activities=True,
    request_to_speak=True,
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
VERSION_SERVEUR = 1  # à augmenter si les permissions, les sujets ou le panneau des boosts changent
VERSION_MODO = 1  # à augmenter si les droits ou l'aide du staff changent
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
            "CREATE TABLE IF NOT EXISTS sanctions(id INTEGER PRIMARY KEY AUTOINCREMENT, guild INT, membre INT,"
            " modo INT, genre TEXT, raison TEXT, quand INT, minutes INT, annulee INT DEFAULT 0);"
            "CREATE TABLE IF NOT EXISTS signalements(message INT PRIMARY KEY, guild INT, salon INT, cible INT,"
            " auteur INT, signaleur INT, motif TEXT, extrait TEXT, traite INT DEFAULT 0);"
            "CREATE TABLE IF NOT EXISTS liens(code TEXT PRIMARY KEY, guild INT, membre INT, source TEXT);"
            "CREATE TABLE IF NOT EXISTS arrivees(guild INT, membre INT, parrain INT, source TEXT, quand INT,"
            " parti INT DEFAULT 0, PRIMARY KEY(guild, membre));"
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

    # modération
    def lignes(self, requete, valeurs):
        curseur = self.c.execute(requete, valeurs)
        noms = [c[0] for c in curseur.description]
        return [dict(zip(noms, ligne)) for ligne in curseur]

    def ajouter_sanction(self, guild, membre, modo, genre, raison, minutes=None):
        return self.c.execute(
            "INSERT INTO sanctions(guild, membre, modo, genre, raison, quand, minutes) VALUES(?,?,?,?,?,?,?)",
            (guild, membre, modo, genre, raison, int(time.time()), minutes)).lastrowid

    def sanctions(self, guild, membre, n=10):
        return self.lignes("SELECT * FROM sanctions WHERE guild=? AND membre=? ORDER BY id DESC LIMIT ?",
                           (guild, membre, n))

    def avertissements(self, guild, membre):
        """Nombre d'avertissements encore en cours."""
        depuis = int(time.time()) - MEMOIRE_AVERTISSEMENTS * 86400
        return self.c.execute("SELECT COUNT(*) FROM sanctions WHERE guild=? AND membre=? AND annulee=0 "
                              "AND genre='avertissement' AND quand>?", (guild, membre, depuis)).fetchone()[0]

    def annuler_avertissement(self, guild, numero):
        trouve = self.lignes("SELECT * FROM sanctions WHERE id=? AND guild=? AND genre='avertissement' AND annulee=0",
                             (numero, guild))
        self.c.execute("UPDATE sanctions SET annulee=1 WHERE id=? AND guild=? AND genre='avertissement'",
                       (numero, guild))
        return trouve[0] if trouve else None

    def ajouter_signalement(self, message, s):
        self.c.execute("INSERT INTO signalements VALUES(?,?,?,?,?,?,?,?,0)", (
            message, s["guild"], s["salon"], s["cible"], s["auteur"], s["signaleur"], s["motif"], s["extrait"]))

    def deja_signale(self, cible):
        return self.c.execute("SELECT 1 FROM signalements WHERE cible=? AND traite=0", (cible,)).fetchone() is not None

    def prendre_signalement(self, message):
        """Le signalement s'il n'était pas traité (il le devient), sinon None."""
        if not self.c.execute("UPDATE signalements SET traite=1 WHERE message=? AND traite=0", (message,)).rowcount:
            return None
        return self.lignes("SELECT * FROM signalements WHERE message=?", (message,))[0]

    def rendre_signalement(self, message):
        self.c.execute("UPDATE signalements SET traite=0 WHERE message=?", (message,))

    # rôles personnels des boosters
    def roles_perso(self, guild):
        return dict(self.c.execute("SELECT cle, id FROM ids WHERE guild=? AND cle LIKE 'perso\\_%' ESCAPE '\\'",
                                   (guild,)).fetchall())

    def oublier(self, guild, cle):
        self.c.execute("DELETE FROM ids WHERE guild=? AND cle=?", (guild, cle))

    # invitations : un lien appartient à un membre (parrain) ou à une source de pub
    def ajouter_lien(self, code, guild, membre=None, source=None):
        self.c.execute("REPLACE INTO liens VALUES(?,?,?,?)", (code, guild, membre, source))

    def lien(self, code):
        return self.c.execute("SELECT membre, source FROM liens WHERE code=?", (code,)).fetchone()

    def code_de(self, guild, membre=None, source=None):
        r = self.c.execute("SELECT code FROM liens WHERE guild=? AND membre IS ? AND source IS ?",
                           (guild, membre, source)).fetchone()
        return r[0] if r else None

    def noter_arrivee(self, guild, membre, parrain, source):
        """La première arrivée compte ; un retour ne change ni le parrain ni la source."""
        self.c.execute("INSERT INTO arrivees VALUES(?,?,?,?,?,0) ON CONFLICT(guild, membre) DO UPDATE SET parti=0",
                       (guild, membre, parrain, source, int(time.time())))

    def noter_depart(self, guild, membre):
        self.c.execute("UPDATE arrivees SET parti=1 WHERE guild=? AND membre=?", (guild, membre))

    def sources(self, guild):
        """(source, arrivés, encore là), les plus utiles d'abord."""
        return self.c.execute(
            "SELECT COALESCE(source, CASE WHEN parrain IS NULL THEN 'origine inconnue' ELSE 'invités par un membre' END) s,"
            " COUNT(*), SUM(1-parti) reste FROM arrivees WHERE guild=? GROUP BY s ORDER BY reste DESC LIMIT 20",
            (guild,)).fetchall()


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
    for element in (*map(MenuRoles, CHOIX), OuvrirTicket(), FermerTicket(), Participer(),
                    *map(BoutonSignalement, ACTIONS_SIGNALEMENT)):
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


# ---------------------------------------------------------------- modération
class Refus(Exception):
    """Action impossible ; le texte est montré au modérateur."""


SANCTIONS = {  # clé -> (nom, message privé envoyé au membre, couleur)
    "avertissement": ("Avertissement", "Tu as reçu un avertissement", 0xFFC04D),
    "sourdine": ("Sourdine", "Tu es en sourdine", 0xFF9F5A),
    "fin_sourdine": ("Fin de sourdine", "Ta sourdine est levée", 0x5FCB94),
    "expulsion": ("Expulsion", "Tu as été expulsé", 0xFF8A5B),
    "bannissement": ("Bannissement", "Tu as été banni", 0xFF6B6B),
    "debannissement": ("Débannissement", None, 0x5FCB94),
}


def en_clair(minutes):
    for taille, nom in ((10080, "semaine"), (1440, "jour"), (60, "heure")):
        if minutes >= taille and minutes % taille == 0:
            n = minutes // taille
            return f"{n} {nom}{'s' if n > 1 else ''}"
    return f"{minutes} min"


def citation(texte, maxi=900):
    texte = (texte or "").strip()
    texte = texte[:maxi] + "…" if len(texte) > maxi else texte
    return "\n".join(f"> {ligne}" for ligne in texte.split("\n")) if texte else "> *(sans texte)*"


def resume_message(message):
    """Texte cité, avec le nom des fichiers joints."""
    fichiers = ", ".join(f.filename for f in message.attachments)
    return citation(message.content) + (f"\n-# Fichiers : {fichiers[:300]}" if fichiers else "")


def carte_signalement(s, issue=None):
    texte = (f"### Message signalé\nDe <@{s['auteur']}> dans <#{s['salon']}>, signalé par <@{s['signaleur']}>\n"
             f"[Voir le message](https://discord.com/channels/{s['guild']}/{s['salon']}/{s['cible']})")
    motif = f"**Motif** : {s['motif']}"
    fin = [f"-# {issue}"] if issue else [ui.ActionRow(*(BoutonSignalement(cle) for cle in ACTIONS_SIGNALEMENT))]
    return [texte, s["extrait"], [motif, *fin]]


ACTIONS_SIGNALEMENT = {  # clé -> (bouton, style, ce qui s'affiche une fois traité)
    "supprimer": ("Supprimer", discord.ButtonStyle.secondary, "message supprimé"),
    "avertir": ("Supprimer et avertir", discord.ButtonStyle.primary, "message supprimé, membre averti"),
    "sourdine": ("Supprimer et sourdine 1 h", discord.ButtonStyle.danger, "message supprimé, sourdine d'une heure"),
    "ignorer": ("Ignorer", discord.ButtonStyle.secondary, "classé sans suite"),
}


class BoutonSignalement(ui.Button):
    def __init__(self, action):
        self.action = action
        nom, style, _ = ACTIONS_SIGNALEMENT[action]
        super().__init__(label=nom, style=style, custom_id=f"nb:signal:{action}")

    async def callback(self, inter: discord.Interaction):
        bot = inter.client
        if not inter.permissions.moderate_members:
            await inter.response.send_message("Réservé aux modérateurs.", ephemeral=True)
            return
        await inter.response.defer()
        s = bot.base.prendre_signalement(inter.message.id)  # un seul modérateur peut le traiter
        if s is None:
            await inter.followup.send("Ce signalement est déjà traité.", ephemeral=True)
            return
        try:
            if self.action in ("avertir", "sourdine"):
                cible = inter.guild.get_member(s["auteur"])
                if cible is None:
                    raise Refus("Ce membre a quitté le serveur : utilise « Supprimer » ou « Ignorer ».")
                genre = "avertissement" if self.action == "avertir" else "sourdine"
                await bot.sanctionner(inter.guild, inter.user, cible, genre, f"Message signalé : {s['motif']}",
                                      60 if genre == "sourdine" else None)
        except Refus as e:
            bot.base.rendre_signalement(inter.message.id)
            await inter.followup.send(str(e), ephemeral=True)
            return
        issue = ACTIONS_SIGNALEMENT[self.action][2]
        if self.action != "ignorer" and not await bot.supprimer_message(s["salon"], s["cible"]):
            issue += " (je n'ai pas pu supprimer le message)"
        await inter.edit_original_response(**carte(
            *carte_signalement(s, f"Traité par {inter.user.mention} : {issue}"), accent=0x9AA3B8))


class FormulaireSignalement(ui.Modal, title="Signaler ce message"):
    motif = ui.TextInput(label="Pourquoi ? Seul le staff le verra.", max_length=300,
                         placeholder="Insultes, spam, contenu choquant…")

    def __init__(self, message):
        super().__init__()
        self.message = message

    async def on_submit(self, inter: discord.Interaction):
        bot, m = inter.client, self.message
        await inter.response.defer(ephemeral=True, thinking=True)
        salon = bot.salon(inter.guild, "signalements")
        if salon is None:
            await inter.followup.send("Le salon des signalements n'existe pas encore, préviens le staff.",
                                      ephemeral=True)
            return
        if not bot.base.deja_signale(m.id):
            s = {"guild": inter.guild_id, "salon": m.channel.id, "cible": m.id, "auteur": m.author.id,
                 "signaleur": inter.user.id, "motif": str(self.motif), "extrait": resume_message(m)}
            envoye = await salon.send(**carte(*carte_signalement(s), ping=bot.role(inter.guild, "role_staff"),
                                              accent=0xFF6B6B))
            bot.base.ajouter_signalement(envoye.id, s)
        await inter.followup.send("Merci, le staff est prévenu. Personne d'autre ne voit ton signalement.",
                                  ephemeral=True)


DUREES = [app_commands.Choice(name=en_clair(m), value=m) for m in (10, 60, 360, 1440, 4320, 10080, 20160)]
LENTEURS = [app_commands.Choice(name=n, value=v) for n, v in (
    ("désactivé", 0), ("5 secondes", 5), ("15 secondes", 15), ("30 secondes", 30),
    ("1 minute", 60), ("5 minutes", 300), ("1 heure", 3600))]
EFFACEMENTS = [app_commands.Choice(name=n, value=v) for n, v in (
    ("aucun", 0), ("la dernière heure", 3600), ("les dernières 24 h", 86400), ("les 7 derniers jours", 604800))]
Raison = app_commands.Range[str, 1, 400]
SalonEcrit = discord.TextChannel | discord.VoiceChannel

AIDE_MODO = [
    "## Commandes de modération\nElles ne marchent que dans ce salon. Rien ne s'affiche dans les discussions.",
    ("### Membres\n"
     "`/modo avertir` : avertissement, avec un message privé\n"
     "`/modo sourdine` et `/modo fin-sourdine` : empêche d'écrire et de parler\n"
     "`/modo expulser` : la personne peut revenir avec une invitation\n"
     "`/modo bannir` et `/modo debannir` : réservé aux admins\n"
     "`/modo dossier` : tout l'historique d'un membre\n"
     "`/modo retirer` : annule un avertissement"),
    ("### Salons\n"
     "`/modo effacer` : supprime les derniers messages d'un salon\n"
     "`/modo verrouiller` et `/modo deverrouiller` : seul le staff peut écrire\n"
     "`/modo mode-lent` : impose une attente entre deux messages"),
    "### Sanctions automatiques\n" + "\n".join(
        f"{n} avertissements en {MEMOIRE_AVERTISSEMENTS} jours : sourdine de {en_clair(m)}"
        for n, m in PALIERS_AVERTISSEMENTS.items()),
]


class Modo(app_commands.Group):
    """Toutes les commandes de modération ; elles ne répondent que dans le salon commandes-modo."""

    def __init__(self):
        super().__init__(name="modo", description="Modération, réservée au staff", guild_only=True,
                         default_permissions=discord.Permissions(moderate_members=True))

    async def interaction_check(self, inter: discord.Interaction):
        salon = inter.client.salon(inter.guild, "modo_commandes")
        if salon is not None and inter.channel_id == salon.id:
            return True
        raise Refus(f"Les commandes de modération se tapent dans {salon.mention}." if salon else
                    "Le salon de modération n'existe pas encore : un admin doit taper /installer.")

    async def punir(self, inter, membre, genre, raison, minutes=None, effacer=0):
        await inter.response.defer(thinking=True)
        texte = await inter.client.sanctionner(inter.guild, inter.user, membre, genre, raison, minutes, effacer)
        await inter.followup.send(texte, allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(description="Avertit un membre en message privé")
    @app_commands.checks.has_permissions(moderate_members=True)
    async def avertir(self, inter: discord.Interaction, membre: discord.Member, raison: Raison):
        await self.punir(inter, membre, "avertissement", raison)

    @app_commands.command(description="Empêche un membre d'écrire et de parler pendant un moment")
    @app_commands.choices(duree=DUREES)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def sourdine(self, inter: discord.Interaction, membre: discord.Member,
                       duree: app_commands.Choice[int], raison: Raison):
        await self.punir(inter, membre, "sourdine", raison, duree.value)

    @app_commands.command(name="fin-sourdine", description="Lève la sourdine d'un membre")
    @app_commands.checks.has_permissions(moderate_members=True)
    async def fin_sourdine(self, inter: discord.Interaction, membre: discord.Member, raison: Raison):
        if not membre.is_timed_out():
            raise Refus(f"{membre.mention} n'est pas en sourdine.")
        await self.punir(inter, membre, "fin_sourdine", raison)

    @app_commands.command(description="Expulse un membre, qui peut revenir avec une invitation")
    @app_commands.checks.has_permissions(kick_members=True)
    async def expulser(self, inter: discord.Interaction, membre: discord.Member, raison: Raison):
        await self.punir(inter, membre, "expulsion", raison)

    @app_commands.command(description="Bannit une personne, même déjà partie (colle son identifiant)")
    @app_commands.describe(messages="ses messages à supprimer")
    @app_commands.choices(messages=EFFACEMENTS)
    @app_commands.checks.has_permissions(ban_members=True)
    async def bannir(self, inter: discord.Interaction, membre: discord.User, raison: Raison,
                     messages: app_commands.Choice[int] | None = None):
        await self.punir(inter, membre, "bannissement", raison, effacer=messages.value if messages else 0)

    @app_commands.command(description="Annule un bannissement")
    @app_commands.describe(membre="colle l'identifiant de la personne, affiché dans le salon sanctions")
    @app_commands.checks.has_permissions(ban_members=True)
    async def debannir(self, inter: discord.Interaction, membre: discord.User, raison: Raison):
        await self.punir(inter, membre, "debannissement", raison)

    @app_commands.command(description="Historique des sanctions d'une personne")
    @app_commands.checks.has_permissions(moderate_members=True)
    async def dossier(self, inter: discord.Interaction, membre: discord.User):
        base, lignes = inter.client.base, []
        for s in base.sanctions(inter.guild_id, membre.id):
            suite = f", {en_clair(s['minutes'])}" if s["minutes"] else ""
            nom = f"{SANCTIONS[s['genre']][0]}{suite}"
            lignes.append(f"**n° {s['id']}**  {f'~~{nom}~~ (retiré)' if s['annulee'] else nom}  <t:{s['quand']}:d>\n"
                          f"-# {s['raison'][:120]} (par <@{s['modo']}>)")
        actifs = base.avertissements(inter.guild_id, membre.id)
        dates = f"Compte créé <t:{int(membre.created_at.timestamp())}:R>"
        if isinstance(membre, discord.Member) and membre.joined_at:
            dates += f", arrivé <t:{int(membre.joined_at.timestamp())}:R>"
        await inter.response.send_message(**carte(
            ui.Section(f"## {discord.utils.escape_markdown(membre.display_name)}\n{membre.mention}\n{dates}\n"
                       f"Avertissements en cours : **{actifs}**",
                       accessory=ui.Thumbnail(membre.display_avatar.url)),
            "\n".join(lignes) or "Aucune sanction."))

    @app_commands.command(description="Annule un avertissement")
    @app_commands.describe(numero="le numéro affiché dans le dossier du membre")
    @app_commands.checks.has_permissions(moderate_members=True)
    async def retirer(self, inter: discord.Interaction, numero: app_commands.Range[int, 1], raison: Raison):
        bot = inter.client
        s = bot.base.annuler_avertissement(inter.guild_id, numero)
        if s is None:
            raise Refus(f"Je ne trouve pas d'avertissement en cours avec le n° {numero}.")
        await inter.response.send_message(f"✅ Avertissement n° {numero} retiré à <@{s['membre']}>.",
                                          allowed_mentions=discord.AllowedMentions.none())
        await bot.noter_salon(inter.guild, "sanctions", f"### Avertissement n° {numero} retiré\n<@{s['membre']}>",
                              f"**Raison** : {raison}\n-# Par {inter.user.mention}", accent=0x5FCB94)

    # --- salons
    def verifier_salon(self, inter, salon, panneaux=False):
        """Protège les salons du staff et, sauf panneaux=True, ceux où seul le bot écrit."""
        genres = {inter.client.base.id(inter.guild_id, cle): (cat, genre)
                  for cat, _, contenu in PLAN for cle, _, genre in contenu}
        cat, genre = genres.get(salon.id, (None, None))
        if cat in PRIVEES or (genre == "lecture" and not panneaux):
            raise Refus(f"{salon.mention} est protégé, je n'y touche pas.")

    async def noter_action(self, inter, texte, raison=None):
        await inter.followup.send(f"✅ {texte}", allowed_mentions=discord.AllowedMentions.none())
        await inter.client.noter_salon(inter.guild, "sanctions", f"### {texte}", "\n".join(
            [*([f"**Raison** : {raison}"] if raison else []), f"-# Par {inter.user.mention}"]), accent=0x9AA3B8)

    @app_commands.command(description="Supprime les derniers messages d'un salon (14 jours maximum)")
    @app_commands.describe(nombre="combien de messages", membre="seulement ceux de cette personne")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def effacer(self, inter: discord.Interaction, salon: SalonEcrit, nombre: app_commands.Range[int, 1, 100],
                      membre: discord.User | None = None):
        self.verifier_salon(inter, salon)
        await inter.response.defer(thinking=True)
        limite, choisis = discord.utils.utcnow() - dt.timedelta(days=13, hours=23), []
        async for m in salon.history(limit=1000 if membre else nombre):
            if m.created_at < limite or len(choisis) == nombre:
                break
            if membre is None or m.author.id == membre.id:
                choisis.append(m)
        if not choisis:
            raise Refus("Aucun message récent à supprimer.")
        await salon.delete_messages(choisis, reason=f"par {inter.user}")
        qui = f" de {membre.mention}" if membre else ""
        await self.noter_action(inter, f"{len(choisis)} message{'s' if len(choisis) > 1 else ''}{qui} "
                                       f"supprimé{'s' if len(choisis) > 1 else ''} dans {salon.mention}")

    async def regler_verrou(self, inter, salon, ferme, raison):
        self.verifier_salon(inter, salon)
        tous = inter.guild.default_role
        if (salon.overwrites_for(tous).send_messages is False) == ferme:
            raise Refus(f"{salon.mention} est déjà {'verrouillé' if ferme else 'ouvert'}.")
        await inter.response.defer(thinking=True)
        equipe = [r for r in (inter.client.role(inter.guild, c) for c in EQUIPE) if r]
        # l'équipe d'abord en fermant, pour qu'elle garde toujours la parole
        for cible in [*equipe, inter.guild.me, tous] if ferme else [tous, inter.guild.me, *equipe]:
            droits = salon.overwrites_for(cible)
            droits.send_messages = (cible != tous) if ferme else None
            droits.send_messages_in_threads = droits.send_messages
            await salon.set_permissions(cible, overwrite=None if droits.is_empty() else droits,
                                        reason=f"par {inter.user} : {raison}"[:500])
        await self.noter_action(inter, f"{salon.mention} {'verrouillé' if ferme else 'déverrouillé'}", raison)

    @app_commands.command(description="Seul le staff peut encore écrire dans le salon")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def verrouiller(self, inter: discord.Interaction, salon: SalonEcrit, raison: Raison):
        await self.regler_verrou(inter, salon, True, raison)

    @app_commands.command(description="Rouvre un salon verrouillé")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def deverrouiller(self, inter: discord.Interaction, salon: SalonEcrit, raison: Raison):
        await self.regler_verrou(inter, salon, False, raison)

    @app_commands.command(name="mode-lent", description="Impose une attente entre deux messages")
    @app_commands.choices(attente=LENTEURS)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def mode_lent(self, inter: discord.Interaction, salon: SalonEcrit, attente: app_commands.Choice[int]):
        self.verifier_salon(inter, salon)
        await inter.response.defer(thinking=True)
        await salon.edit(slowmode_delay=attente.value, reason=f"par {inter.user}")
        await self.noter_action(inter, f"Mode lent dans {salon.mention} : {attente.name}")


async def erreur_commande(inter: discord.Interaction, erreur):
    """Toute erreur de commande : une phrase claire, visible seulement par la personne."""
    cause = erreur.original if isinstance(erreur, app_commands.CommandInvokeError) else erreur
    if isinstance(cause, Refus):
        texte = str(cause)
    elif isinstance(cause, app_commands.CheckFailure):
        texte = "Tu n'as pas la permission d'utiliser cette commande."
    elif isinstance(cause, app_commands.TransformerError):
        texte = "Je ne trouve pas cette personne sur le serveur."
    elif isinstance(cause, discord.Forbidden):
        texte = "Discord me refuse cette action : vérifie que mon rôle est tout en haut de la liste."
    else:
        texte = "Une erreur est survenue, rien n'est garanti. Elle est notée dans le journal du bot."
        log.error("commande %s", inter.command.qualified_name if inter.command else "?", exc_info=cause)
    try:
        if inter.response.is_done():
            await inter.delete_original_response()  # retire le « réfléchit… », puis répond en privé
            await inter.followup.send(texte, ephemeral=True)
        else:
            await inter.response.send_message(texte, ephemeral=True)
    except discord.HTTPException as e:
        log.warning("réponse d'erreur : %s", e)


# ---------------------------------------------------------------- bot
class NuitBlanche(discord.Client):
    def __init__(self, chemin_base=DOSSIER / "nuitblanche.db", lire_messages=False):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = lire_messages  # pour le suivi des messages supprimés ou modifiés
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions(
            everyone=False, roles=False, users=True))
        self.base = Base(chemin_base)
        self.tree = app_commands.CommandTree(self)
        self.tree.error(erreur_commande)
        self.pret = False
        self.usages = {}  # serveur -> {code d'invitation: nombre d'utilisations}
        self.verrou_invitations = asyncio.Lock()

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

    async def on_invite_create(self, invitation):
        if invitation.guild:
            self.usages.setdefault(invitation.guild.id, {})[invitation.code] = invitation.uses or 0

    async def on_guild_join(self, guild):
        await self.brancher(guild)

    async def brancher(self, guild):
        self.tree.copy_global_to(guild=guild)
        try:
            await self.tree.sync(guild=guild)
        except Exception as e:  # le reste du bot doit démarrer quand même
            log.warning("commandes non mises à jour sur %s : %s", guild, e)
        await self.lire_invitations(guild)

    # --- installation (relançable : recrée ce qui manque, remet les noms du plan)
    async def garantir_role(self, guild, existants, cle, nom, couleur, perms=None, separe=False):
        """Crée le rôle, ou remet son nom (et son style si le design a changé) ; renvoie le rôle."""
        role = existants.get(self.base.id(guild.id, cle))
        if role is None:
            permises = (perms.value if perms else 0) & guild.me.guild_permissions.value
            role = await guild.create_role(name=nom, color=couleur, hoist=separe,
                                           permissions=discord.Permissions(permises))
            self.base.noter(guild.id, cle, role.id)
            return role
        modifs = {"name": nom} if role.name != nom else {}
        if self.base.id(guild.id, "design") != VERSION_DESIGN:
            if role.color.value != couleur:
                modifs["color"] = couleur
            if role.hoist != separe:
                modifs["hoist"] = separe
        if perms and self.base.id(guild.id, "serveur") != VERSION_SERVEUR:
            # on ajoute sans rien retirer, et seulement ce que le bot a lui-même le droit de donner
            voulues = role.permissions.value | (perms.value & guild.me.guild_permissions.value)
            if voulues != role.permissions.value:
                modifs["permissions"] = discord.Permissions(voulues)
        if modifs:
            await role.edit(**modifs)
        return role

    async def installer_roles(self, guild):
        existants = {r.id: r for r in await guild.fetch_roles()}
        ordre = []
        for cle, nom, couleur, perms, separe in GRADES:
            ordre.append(await self.garantir_role(guild, existants, cle, nom, couleur, perms, separe))
        # rôles des boosters : au-dessus des couleurs, sous l'équipe
        ordre += [existants[i] for i in self.base.roles_perso(guild.id).values() if i in existants]
        for k, _, nom, couleur in CHOIX["couleur"][3]:
            ordre.append(await self.garantir_role(guild, existants, f"choix_couleur_{k}", nom, couleur))
        if guild.premium_subscriber_role:  # Discord le crée au premier boost
            ordre.append(await self.habiller_role_boost(guild))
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

    async def habiller_role_boost(self, guild):
        role = guild.premium_subscriber_role
        if role.name != "Booster" or not role.hoist:
            try:
                await role.edit(name="Booster", color=0xFF8FDB, hoist=True)
            except discord.HTTPException as e:
                log.warning("rôle booster : %s", e)
        return role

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
        equipe = [grades[cle] for cle in EQUIPE]
        prive = {tous: discord.PermissionOverwrite(view_channel=False), moi: ecrire, **dict.fromkeys(equipe, ecrire)}
        # les suivis : l'équipe lit, mais ne peut ni écrire ni effacer de traces
        lire = discord.PermissionOverwrite(view_channel=True, send_messages=False, manage_messages=False)
        suivi = {**prive, **dict.fromkeys(equipe, lire)}
        maj_serveur = self.base.id(guild.id, "serveur") != VERSION_SERVEUR
        maj_modo = self.base.id(guild.id, "modo") != VERSION_MODO
        lecture = {tous: discord.PermissionOverwrite(send_messages=False, create_public_threads=False,
                                                     create_private_threads=False,
                                                     send_messages_in_threads=True),
                   moi: discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                    create_private_threads=True)}
        salons, places = {}, []
        for rang_cat, (cle_cat, nom_cat, contenu) in enumerate(PLAN):
            cat = self.salon(guild, cle_cat)
            if cat is None:
                cat = await guild.create_category(nom_cat, overwrites=prive if cle_cat in PRIVEES else {})
                self.base.noter(guild.id, cle_cat, cat.id)
            else:
                modifs = {"name": nom_cat} if cat.name != nom_cat else {}
                if cle_cat in PRIVEES and maj_modo:
                    modifs["overwrites"] = {**cat.overwrites, **prive}
                if modifs:
                    await cat.edit(**modifs)
            places.append({"id": cat.id, "position": rang_cat})
            for rang, (cle, nom, genre) in enumerate(contenu):
                s = self.salon(guild, cle)
                droits = {"suivi": suivi, "lecture": lecture}.get(genre, prive if cle_cat in PRIVEES else None)
                if s is None:
                    if genre == "vocal":
                        s = await cat.create_voice_channel(nom)
                    elif droits:
                        s = await cat.create_text_channel(nom, overwrites=droits)
                    else:
                        s = await cat.create_text_channel(nom)
                    self.base.noter(guild.id, cle, s.id)
                else:
                    modifs = {}
                    if s.name != nom:
                        modifs["name"] = nom
                    if s.category_id != cat.id:
                        modifs["category"] = cat
                    if cle_cat in PRIVEES and maj_modo:
                        modifs["overwrites"] = {**s.overwrites, **droits}
                    if modifs:
                        await s.edit(**modifs)
                if maj_serveur and genre == "texte" and cle_cat not in PRIVEES:
                    modifs = {}
                    if cle in SUJETS and not s.topic:
                        modifs["topic"] = SUJETS[cle]
                    if cle in LENTEUR and not s.slowmode_delay:
                        modifs["slowmode_delay"] = LENTEUR[cle]
                    if modifs:
                        await s.edit(**modifs)
                salons[cle] = s
                places.append({"id": s.id, "position": rang})
        try:
            await self.http.bulk_channel_update(guild.id, places)
        except discord.HTTPException as e:
            log.warning("ordre des salons : %s", e)
            notes.append("je n'ai pas pu ranger l'ordre des salons.")
        await guild.edit(
            afk_channel=salons["afk"], afk_timeout=900, system_channel=salons["general"],
            # le bot accueille et remercie déjà : on coupe les messages automatiques de Discord
            system_channel_flags=discord.SystemChannelFlags(
                join_notifications=False, premium_subscriptions=False, guild_reminder_notifications=False,
                join_notification_replies=False))

        try:
            await self.installer_emojis(guild)
        except discord.HTTPException as e:
            log.warning("emojis : %s", e)
            notes.append("il me manque la permission « Créer des expressions » pour les emojis : "
                         "active-la sur mon rôle, puis relance /installer.")

        if self.base.id(guild.id, "design") != VERSION_DESIGN:
            await self.poser_panneaux(guild, salons)
            self.base.noter(guild.id, "design", VERSION_DESIGN)
        if maj_modo:
            ancien = self.base.id(guild.id, "aide_modo")
            if ancien:
                await self.supprimer_message(salons["modo_commandes"].id, ancien)
            aide = await salons["modo_commandes"].send(**carte(*AIDE_MODO))
            self.base.noter(guild.id, "aide_modo", aide.id)
            self.base.noter(guild.id, "modo", VERSION_MODO)
        notes += await self.installer_serveur(guild, salons, maj_serveur)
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

    # --- configuration générale : permissions, boosts, accueil Discord
    async def installer_serveur(self, guild, salons, maj):
        notes = []
        manque = [nom for nom, ok in PERMISSIONS if ok and not getattr(guild.me.guild_permissions, nom)]
        if maj:
            tous, moi = guild.default_role, guild.me.guild_permissions.value
            voulues = (tous.permissions.value | moi) & PERMS_MEMBRE.value
            if voulues != tous.permissions.value:
                try:
                    await tous.edit(permissions=discord.Permissions(voulues))
                except discord.HTTPException as e:
                    log.warning("permissions de base : %s", e)
                    notes.append("je n'ai pas pu régler les permissions de @everyone.")
            ancien = self.base.id(guild.id, "panneau_boosts")
            if ancien:
                await self.supprimer_message(salons["boosts"].id, ancien)
            panneau = await salons["boosts"].send(**self.panneau_boosts(guild, salons["commandes"]))
            self.base.noter(guild.id, "panneau_boosts", panneau.id)
            if not manque:  # sinon on recommence au prochain /installer, avec les nouvelles permissions
                self.base.noter(guild.id, "serveur", VERSION_SERVEUR)
        await self.appliquer_boosts(guild)

        if "COMMUNITY" in guild.features:
            try:
                await self.installer_accueil(guild, salons)
            except (discord.HTTPException, ValueError) as e:
                log.warning("accueil Discord : %s", e)
                notes.append("je n'ai pas pu régler l'accueil des nouveaux (Paramètres du serveur > Accueil).")
        else:
            notes.append("active la Communauté (Paramètres du serveur > Activer la Communauté, règles : "
                         f"{salons['regles'].mention}, mises à jour : {salons['staff_chat'].mention}), "
                         "puis relance /installer.")
        if manque:
            log.warning("permissions absentes : %s", ", ".join(manque))
            lien = discord.utils.oauth_url(self.user.id, permissions=PERMISSIONS, guild=guild,
                                           scopes=("bot", "applications.commands"))
            notes.append(f"il me manque des permissions : [clique ici](<{lien}>), valide, puis relance /installer.")
        url = await self.lien_invitation(guild, source="lien général")
        if url:
            notes.append(f"ton lien d'invitation permanent : {url}")
        return notes

    def panneau_boosts(self, guild, commandes):
        nombre = guild.premium_subscription_count or 0
        suivant = next(((i, b) for i, b in enumerate(BOOSTS, 1) if nombre < b), None)
        etat = (f"{jauge(nombre, suivant[1])}\n**{nombre}** boost{'s' if nombre > 1 else ''} sur {suivant[1]} "
                f"pour le niveau {suivant[0]}." if suivant else f"**{nombre}** boosts, niveau maximum atteint. Merci !")
        return carte(
            "Booster aide tout le serveur : meilleur son en vocal, plus d'emojis, et une bannière aux niveaux suivants.",
            "### Ce que tu reçois\n"
            f"Un rôle à ton nom, avec la couleur que tu veux : tape `/mon-role` dans {commandes.mention}\n"
            "Ta place à part dans la liste des membres\nUn merci public dans le salon général",
            etat, image="boosts", accent=0xFF8FDB)

    async def appliquer_boosts(self, guild):
        """Utilise ce que le niveau de boost débloque."""
        debit = int(min(guild.bitrate_limit, 384000))
        for _, _, contenu in PLAN:
            for cle, _, genre in contenu:
                salon = self.salon(guild, cle) if genre == "vocal" else None
                if salon and salon.bitrate != debit:
                    try:
                        await salon.edit(bitrate=debit)
                    except discord.HTTPException as e:
                        log.warning("qualité audio : %s", e)
        fond, modifs = DOSSIER / "images" / "serveur.png", {}
        if fond.exists():
            if "BANNER" in guild.features and guild.banner is None:
                modifs["banner"] = fond.read_bytes()
            if "INVITE_SPLASH" in guild.features and guild.splash is None:
                modifs["splash"] = fond.read_bytes()
        if modifs:
            try:
                await guild.edit(**modifs)
            except discord.HTTPException as e:
                log.warning("bannière du serveur : %s", e)

    async def installer_accueil(self, guild, salons):
        """Questions posées par Discord à l'arrivée ; un accueil déjà réglé n'est pas remplacé."""
        actuel = await guild.onboarding()
        if actuel.enabled or actuel.prompts:
            return
        questions = []
        for cle, titre in (("jeu", "À quoi tu joues ?"), ("passion", "Qu'est-ce qui te passionne ?"),
                           ("notif", "De quoi veux-tu être prévenu ?")):
            options = []
            for k, emoji, nom, _ in CHOIX[cle][3]:
                role = self.role(guild, f"choix_{cle}_{k}")
                if role:
                    options.append(discord.OnboardingPromptOption(title=nom, emoji=emoji, roles=[role]))
            questions.append(discord.OnboardingPrompt(
                type=discord.OnboardingPromptType.multiple_choice, title=titre, options=options,
                single_select=False, required=False, in_onboarding=True))
        visibles = [salons[cle] for cat, _, contenu in PLAN if cat not in PRIVEES
                    for cle, _, genre in contenu if genre != "vocal"]
        await guild.edit_onboarding(prompts=questions, default_channels=visibles, enabled=True,
                                    mode=discord.OnboardingMode.default)

    async def on_guild_update(self, avant, apres):
        if apres.premium_tier > avant.premium_tier:
            await self.appliquer_boosts(apres)

    async def on_member_update(self, avant, apres):
        if avant.premium_since is None and apres.premium_since:
            await self.remercier_boost(apres)
        elif avant.premium_since and apres.premium_since is None:
            await self.retirer_role_perso(apres.guild, apres.id)

    async def remercier_boost(self, membre):
        guild = membre.guild
        if guild.premium_subscriber_role:
            await self.habiller_role_boost(guild)
        commandes, salon = self.salon(guild, "commandes"), self.salon(guild, "general")
        if salon:
            await salon.send(**carte(ui.Section(
                f"## Merci {membre.mention} !\nTon boost fait grandir le serveur.\nChoisis ton rôle et ta couleur avec "
                f"`/mon-role`{f' dans {commandes.mention}' if commandes else ''}.",
                accessory=ui.Thumbnail(membre.display_avatar.url)), ping=membre, accent=0xFF8FDB))
        boosts, panneau = self.salon(guild, "boosts"), self.base.id(guild.id, "panneau_boosts")
        if boosts and panneau and commandes:
            options = self.panneau_boosts(guild, commandes)
            fichier = options.pop("file", None)
            try:
                await boosts.get_partial_message(panneau).edit(
                    **options, **({"attachments": [fichier]} if fichier else {}))
            except discord.HTTPException as e:
                log.warning("panneau des boosts : %s", e)

    async def retirer_role_perso(self, guild, membre_id):
        cle = f"perso_{membre_id}"
        role = self.role(guild, cle)
        self.base.oublier(guild.id, cle)
        if role:
            try:
                await role.delete(reason="fin du boost")
            except discord.HTTPException as e:
                log.warning("rôle personnel : %s", e)

    async def regler_role_perso(self, membre, nom, couleur):
        """Crée ou modifie le rôle personnel d'un booster, juste au-dessus des couleurs."""
        guild, cle = membre.guild, f"perso_{membre.id}"
        role = self.role(guild, cle)
        if role:
            await role.edit(name=nom, color=couleur)
        else:
            role = await guild.create_role(name=nom, color=couleur, permissions=discord.Permissions.none())
            self.base.noter(guild.id, cle, role.id)
            repere = self.role(guild, f"choix_couleur_{CHOIX['couleur'][3][0][0]}")
            if repere:
                try:
                    await role.edit(position=repere.position + 1)
                except discord.HTTPException as e:
                    log.warning("place du rôle personnel : %s", e)
        if role not in membre.roles:
            await membre.add_roles(role)
        return role

    # --- invitations suivies
    async def lire_invitations(self, guild):
        """Mémorise les compteurs d'invitations et renvoie les liens dont le compteur a augmenté."""
        try:
            invitations = await guild.invites()
        except Exception as e:  # sans cette liste, l'accueil doit marcher quand même
            log.warning("invitations illisibles : %s", e)
            return []
        avant = self.usages.get(guild.id)
        self.usages[guild.id] = {i.code: i.uses or 0 for i in invitations}
        return [] if avant is None else [i for i in invitations if (i.uses or 0) > avant.get(i.code, 0)]

    async def origine(self, membre):
        """(parrain, source) du nouveau membre ; (None, None) dans le doute."""
        async with self.verrou_invitations:
            utilisees = await self.lire_invitations(membre.guild)
        if len(utilisees) != 1:
            return None, None
        lien = self.base.lien(utilisees[0].code)
        if lien:
            parrain, source = lien
        else:
            inviteur = utilisees[0].inviter
            parrain, source = (inviteur.id if inviteur and not inviteur.bot else None), None
        return (None if parrain == membre.id else parrain), source

    async def lien_invitation(self, guild, membre=None, source=None):
        """Lien permanent d'un membre ou d'une source de pub, créé une seule fois."""
        code = self.base.code_de(guild.id, membre, source)
        if code and code in self.usages.get(guild.id, {}):
            return f"https://discord.gg/{code}"
        salon = self.salon(guild, "bienvenue")
        if salon is None:
            return None
        try:
            invitation = await salon.create_invite(max_age=0, max_uses=0, unique=True,
                                                   reason=f"lien de {membre or source}")
        except discord.HTTPException as e:
            log.warning("invitation : %s", e)
            return None
        self.usages.setdefault(guild.id, {})[invitation.code] = 0
        self.base.ajouter_lien(invitation.code, guild.id, membre, source)
        return f"https://discord.gg/{invitation.code}"

    async def suivre_arrivee(self, membre, nombre):
        """Note l'origine du membre et fête les paliers."""
        guild = membre.guild
        parrain, source = await self.origine(membre)
        self.base.noter_arrivee(guild.id, membre.id, parrain, source)
        if nombre in PALIERS_MEMBRES and not self.base.id(guild.id, f"palier_{nombre}"):
            self.base.noter(guild.id, f"palier_{nombre}", 1)
            annonces = self.salon(guild, "annonces")
            if annonces:
                suite = (f"{jauge(nombre, OBJECTIF)}\nProchain objectif : {OBJECTIF}. Tape `/inviter` pour amener un ami."
                         if nombre < OBJECTIF else "Merci à tous ceux qui font vivre ce salon.")
                await annonces.send(**carte(f"## On est {nombre} !\n{suite}", image="lounge"))
        return parrain, source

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
        origine = ""
        try:
            parrain, source = await self.suivre_arrivee(membre, n)
            origine = f", invité par <@{parrain}>" if parrain else f", via {source}" if source else ""
        except discord.HTTPException as e:
            log.warning("suivi de l'arrivée : %s", e)
        await self.noter_journal(guild, f"📥 {membre} est arrivé{origine} ({n} membres)")

    async def on_member_remove(self, membre):
        self.base.noter_depart(membre.guild.id, membre.id)
        await self.retirer_role_perso(membre.guild, membre.id)
        await self.noter_journal(membre.guild, f"📤 {membre} est parti")

    async def noter_journal(self, guild, texte):
        salon = self.salon(guild, "journal")
        if salon:
            await salon.send(texte, allowed_mentions=discord.AllowedMentions.none())

    # --- modération
    async def noter_salon(self, guild, cle, *blocs, accent=AMBRE):
        salon = self.salon(guild, cle)
        if salon:
            try:
                await salon.send(**carte(*blocs, accent=accent))
            except discord.HTTPException as e:
                log.warning("salon %s : %s", cle, e)

    async def supprimer_message(self, salon_id, message_id):
        """Vrai si le message n'existe plus."""
        salon = self.get_channel(salon_id)
        try:
            if salon is None:
                salon = await self.fetch_channel(salon_id)
            await salon.get_partial_message(message_id).delete()
        except discord.NotFound:
            return True
        except discord.HTTPException as e:
            log.warning("suppression : %s", e)
            return False
        return True

    def verifier_cible(self, guild, modo, cible):
        if cible.id in (modo.id, guild.me.id):
            raise Refus("Choisis quelqu'un d'autre que toi ou moi.")
        if cible.id == guild.owner_id:
            raise Refus("Le propriétaire du serveur ne peut pas être sanctionné.")
        if not isinstance(cible, discord.Member):
            return  # déjà parti : aucun rôle à comparer
        if modo.id != guild.owner_id and cible.top_role >= modo.top_role:
            raise Refus(f"{cible.mention} a un rôle égal ou supérieur au tien.")
        if cible.top_role >= guild.me.top_role:
            raise Refus(f"Le rôle de {cible.mention} est au-dessus du mien : monte mon rôle tout en haut.")

    async def prevenir(self, guild, cible, genre, raison, minutes):
        """Message privé au membre ; renvoie le message, ou None s'il ne peut pas le recevoir."""
        titre = SANCTIONS[genre][1]
        if titre is None or cible.bot or not isinstance(cible, discord.Member):
            return None
        pendant = f" pendant {en_clair(minutes)}" if minutes else ""
        try:
            return await cible.send(**carte(f"## {titre}{pendant}\nServeur : **{guild.name}**",
                                            f"**Raison** : {raison}", accent=SANCTIONS[genre][2]))
        except discord.HTTPException:
            return None

    async def sanctionner(self, guild, modo, cible, genre, raison, minutes=None, effacer=0):
        """Applique une sanction, prévient le membre et note tout ; renvoie le résumé pour le modérateur."""
        self.verifier_cible(guild, modo, cible)
        motif = f"par {modo} : {raison}"[:500]
        avant = genre in ("expulsion", "bannissement")  # après, le membre n'est plus joignable
        mp = await self.prevenir(guild, cible, genre, raison, minutes) if avant else None
        try:
            if genre == "sourdine":
                await cible.timeout(dt.timedelta(minutes=minutes), reason=motif)
            elif genre == "fin_sourdine":
                await cible.timeout(None, reason=motif)
            elif genre == "expulsion":
                await guild.kick(cible, reason=motif)
            elif genre == "bannissement":
                await guild.ban(cible, reason=motif, delete_message_seconds=effacer)
            elif genre == "debannissement":
                await guild.unban(cible, reason=motif)
        except discord.HTTPException as e:
            if mp:  # la sanction n'a pas eu lieu : on retire l'annonce
                try:
                    await mp.delete()
                except discord.HTTPException:
                    pass
            if genre == "debannissement" and isinstance(e, discord.NotFound):
                raise Refus(f"{cible.mention} n'est pas banni.") from e
            log.warning("sanction %s : %s", genre, e)
            raise Refus(f"Discord a refusé la sanction : {e.text or e}") from e
        numero = self.base.ajouter_sanction(guild.id, cible.id, modo.id, genre, raison, minutes)
        if not avant:
            mp = await self.prevenir(guild, cible, genre, raison, minutes)

        nom, titre, couleur = SANCTIONS[genre]
        details = f" ({en_clair(minutes)})" if minutes else ""
        actifs = self.base.avertissements(guild.id, cible.id) if genre == "avertissement" else 0
        if actifs:
            details = f" ({actifs} en cours)"
        prevenu = "" if titre is None or mp else "\n-# Le membre n'a pas pu être prévenu en message privé."
        await self.noter_salon(
            guild, "sanctions", f"### {nom} n° {numero}{details}\n{cible.mention}  `{cible.id}`",
            f"**Raison** : {raison}\n-# Par {modo.mention}{prevenu}", accent=couleur)
        resume = f"✅ {nom} n° {numero}{details} : {cible.mention}{prevenu}"

        palier = PALIERS_AVERTISSEMENTS.get(actifs)
        fin = cible.timed_out_until if palier else None
        if palier and not (fin and fin > discord.utils.utcnow() + dt.timedelta(minutes=palier)):  # jamais raccourcir
            try:
                resume += "\n" + await self.sanctionner(
                    guild, guild.me, cible, "sourdine", f"{actifs} avertissements en cours", palier)
            except Refus as e:
                resume += f"\nSourdine automatique impossible : {e}"
        return resume

    async def on_audit_log_entry_create(self, entree):
        """Note aussi les sanctions faites à la main dans Discord (il faut « Voir les logs du serveur »)."""
        if entree.user_id is None or entree.user_id == self.user.id or entree.target is None:
            return
        A, minutes, fin = discord.AuditLogAction, None, None
        genre = {A.ban: "bannissement", A.unban: "debannissement", A.kick: "expulsion"}.get(entree.action)
        if entree.action == A.member_update and hasattr(entree.changes.after, "timed_out_until"):
            fin = entree.changes.after.timed_out_until
            genre = "sourdine" if fin else "fin_sourdine"
            minutes = max(1, round((fin - entree.created_at).total_seconds() / 60)) if fin else None
        if genre is None:
            return
        guild, cible, raison = entree.guild, entree.target.id, entree.reason or "aucune raison donnée"
        numero = self.base.ajouter_sanction(guild.id, cible, entree.user_id, genre, raison, minutes)
        nom, _, couleur = SANCTIONS[genre]
        await self.noter_salon(
            guild, "sanctions", f"### {nom} n° {numero}{f' ({en_clair(minutes)})' if minutes else ''}\n<@{cible}>  `{cible}`",
            f"**Raison** : {raison[:400]}\n-# Par <@{entree.user_id}>, à la main dans Discord", accent=couleur)

    def a_suivre(self, message):
        """Messages des membres, hors salons du staff."""
        if message.guild is None or message.author.bot or not self.intents.message_content:
            return False
        categorie = getattr(message.channel, "category_id", None)
        return categorie is None or categorie not in [self.base.id(message.guild.id, c) for c in PRIVEES]

    async def on_message_delete(self, message):
        if self.a_suivre(message) and (message.content or message.attachments):
            await self.noter_salon(
                message.guild, "messages", f"### Message supprimé\n{message.author.mention} dans "
                f"{message.channel.mention}", resume_message(message), accent=0xFF6B6B)

    async def on_message_edit(self, avant, apres):
        if self.a_suivre(apres) and avant.content and avant.content != apres.content:
            await self.noter_salon(
                apres.guild, "messages", f"### Message modifié\n{apres.author.mention} dans "
                f"{apres.channel.mention}, [voir]({apres.jump_url})",
                f"**Avant**\n{citation(avant.content)}\n**Après**\n{citation(apres.content)}", accent=0x9AA3B8)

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
    bot.tree.add_command(Modo())

    @bot.tree.context_menu(name="Signaler au staff")
    @app_commands.guild_only()
    async def signaler(inter: discord.Interaction, message: discord.Message):
        if message.author.bot or message.author.id == inter.user.id:
            await inter.response.send_message("Tu ne peux pas signaler ce message.", ephemeral=True)
            return
        await inter.response.send_modal(FormulaireSignalement(message))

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


    @bot.tree.command(name="inviter", description="Ton lien personnel pour inviter des amis")
    @app_commands.guild_only()
    async def inviter(inter: discord.Interaction):
        await inter.response.defer(ephemeral=True, thinking=True)
        guild = inter.guild
        url = await bot.lien_invitation(guild, membre=inter.user.id)
        if url is None:
            raise Refus("Je n'arrive pas à créer ton lien, préviens le staff.")
        humains = sum(not m.bot for m in guild.members)
        blocs = [f"## Ton lien d'invitation\n{url}",
                 "Envoie-le à des gens que tu connais, pas en pub sur d'autres serveurs."]
        if humains < OBJECTIF:
            blocs.append(f"{jauge(humains, OBJECTIF)}\n{humains} sur {OBJECTIF} membres.")
        await inter.followup.send(**carte(*blocs), ephemeral=True)

    @bot.tree.command(name="mon-role", description="Boosters : ton rôle personnel, avec ta couleur")
    @app_commands.describe(nom="le nom du rôle", couleur="un code couleur, par exemple #FF8FDB")
    @app_commands.guild_only()
    async def mon_role(inter: discord.Interaction, nom: app_commands.Range[str, 2, 30], couleur: str):
        if inter.user.premium_since is None:
            raise Refus("Cette commande est réservée aux boosters du serveur.")
        if NOMS_RESERVES.search(nom) or "@" in nom:
            raise Refus("Ce nom ressemble à un rôle officiel, choisis-en un autre.")
        code = re.fullmatch(r"#?([0-9a-fA-F]{6})", couleur.strip())
        if code is None:
            raise Refus("Écris la couleur comme ceci : #FF8FDB. Cherche « color picker » sur Google pour trouver la tienne.")
        await inter.response.defer(ephemeral=True, thinking=True)
        # 0 veut dire « sans couleur » pour Discord : on prend le noir le plus proche
        role = await bot.regler_role_perso(inter.user, nom.strip(), int(code[1], 16) or 1)
        await inter.followup.send(f"C'est fait : {role.mention}", ephemeral=True)

    @bot.tree.command(name="lien-pub", description="Un lien d'invitation par site, pour savoir d'où viennent les membres")
    @app_commands.describe(source="où tu vas le mettre : disboard, tiktok, topgg…")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def lien_pub(inter: discord.Interaction, source: app_commands.Range[str, 2, 30]):
        await inter.response.defer(ephemeral=True, thinking=True)
        nom = source.strip().lower()
        url = await bot.lien_invitation(inter.guild, source=nom)
        if url is None:
            raise Refus("Je n'arrive pas à créer le lien : relance /installer.")
        await inter.followup.send(f"Lien pour **{discord.utils.escape_markdown(nom)}** : {url}", ephemeral=True)

    @bot.tree.command(name="arrivees", description="D'où viennent les membres, et combien sont restés")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def arrivees(inter: discord.Interaction):
        lignes = [f"**{discord.utils.escape_markdown(s)}** : {n} arrivé{'s' if n > 1 else ''}, {reste} encore là"
                  for s, n, reste in bot.base.sources(inter.guild_id)]
        await inter.response.send_message(**carte(
            "## D'où viennent les membres", "\n".join(lignes) or "Aucune arrivée depuis la mise en place du suivi."),
            ephemeral=True)


def main():
    load_dotenv(DOSSIER / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("Colle le token de ton bot dans le fichier .env, après DISCORD_TOKEN=")
    # d'abord avec la lecture des messages ; si l'option n'est pas activée dans le portail, on fait sans
    for lire_messages in (True, False):
        bot = NuitBlanche(lire_messages=lire_messages)
        ajouter_commandes(bot)
        try:
            bot.run(token, root_logger=True, **({} if lire_messages else {"log_handler": None}))
            return
        except discord.LoginFailure:
            raise SystemExit("Token refusé : vérifie le fichier .env.")
        except discord.PrivilegedIntentsRequired:
            if lire_messages:
                log.warning("suivi des messages désactivé : active « Message Content Intent » dans l'onglet Bot du "
                            "portail Discord, puis redémarre le bot.")
    raise SystemExit("Active « Server Members Intent » dans l'onglet Bot du portail Discord.")


if __name__ == "__main__":
    main()
