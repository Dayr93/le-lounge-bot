# Bot du Lounge

Bot Discord du serveur « Le Lounge » : installation du serveur, rôles, niveaux vocaux, tickets et giveaways.
Voir [LISEZ-MOI.txt](LISEZ-MOI.txt) pour le créer de zéro.

## Mises à jour automatiques

La machine qui héberge le bot vérifie la branche `main` toutes les 2 minutes, installe la nouveauté et relance le bot.
Si le bot ne tient pas 25 secondes, l'ancienne version est remise.
Tout ce qui arrive sur `main` est donc exécuté sur cette machine.

Mise en place, une seule fois : `bash installation/maj-auto.sh`

Le fichier `.env` (token) et `nuitblanche.db` (données) restent sur la machine et ne doivent jamais être publiés ici.
