#!/bin/bash
# Met en place les mises à jour automatiques du bot. À lancer une seule fois, sans sudo.
set -euo pipefail

DEPOT=${DEPOT:-https://github.com/Dayr93/le-lounge-bot.git}
SERVICE=nuitblanche
BOT=$HOME/nuit-blanche-bot
COPIE=$HOME/le-lounge-depot

stop() { echo "❌ $1"; exit 1; }
[ "$(id -u)" -ne 0 ] || stop "Lance cette commande sans sudo."
[ -f "$BOT/.env" ] || stop "Je ne trouve pas $BOT/.env : je m'arrête sans rien changer."
PYTHON=$(systemctl show "$SERVICE" -p ExecStart --value | sed -n 's/.*path=\([^ ;]*\).*/\1/p')
[ -x "$PYTHON" ] || stop "Je ne trouve pas le Python du service $SERVICE : je m'arrête sans rien changer."

echo "1/4 Sauvegarde du bot…"
sudo systemctl stop "$SERVICE"
trap 'sudo systemctl start "$SERVICE"' EXIT  # quoi qu'il arrive, le bot repart
cp -a "$BOT" "$HOME/sauvegarde-$(date +%F-%H%M%S)"
sudo systemctl start "$SERVICE"
trap - EXIT

echo "2/4 Téléchargement du dépôt…"
command -v git >/dev/null || { sudo apt-get update -qq; sudo apt-get install -y -qq git >/dev/null; }
[ -d "$COPIE/.git" ] || git clone -q --depth 1 --branch main "$DEPOT" "$COPIE"

echo "3/4 Installation de la vérification automatique…"
{
  printf '#!/bin/bash\nQUI=%q\nMAISON=%q\nBOT=%q\nCOPIE=%q\nPYTHON=%q\nSERVICE=%q\n' \
    "$USER" "$HOME" "$BOT" "$COPIE" "$PYTHON" "$SERVICE"
  cat <<'MAJ'
# Installe la dernière version du dépôt, et revient en arrière si le bot ne redémarre pas.
set -euo pipefail
ETAT=/var/lib/le-lounge-maj
FICHIERS="bot.py requirements.txt LISEZ-MOI.txt logo.png images emojis"
mkdir -p "$ETAT"
exec 9>"$ETAT/verrou"; flock -n 9 || exit 0

# tout ce qui vient du dépôt est manipulé avec le compte normal, jamais en administrateur
lui() { runuser -u "$QUI" -- env HOME="$MAISON" "$@"; }
copier() { (cd "$1" && for f in $FICHIERS; do [ ! -e "$f" ] || lui cp -r "$f" "$2/" || exit 1; done); }
tient() {  # vrai si le bot tourne encore, sans avoir redémarré, 25 secondes plus tard
  local pid; sleep 5; pid=$(systemctl show "$SERVICE" -p MainPID --value); sleep 20
  [ "$pid" != 0 ] && systemctl is-active -q "$SERVICE" && [ "$pid" = "$(systemctl show "$SERVICE" -p MainPID --value)" ]
}
refuser() { echo "$NOUVEAU" > "$ETAT/refusee"; echo "❌ version ${NOUVEAU:0:7} refusée : $1"; exit 1; }

EN_LIGNE=$(lui git -C "$COPIE" ls-remote origin refs/heads/main | cut -f1)
[ -n "$EN_LIGNE" ] || exit 1
for deja in installee refusee; do
  [ "$(cat "$ETAT/$deja" 2>/dev/null)" != "$EN_LIGNE" ] || exit 0
done

lui git -C "$COPIE" fetch -q --depth 1 origin main
NOUVEAU=$(lui git -C "$COPIE" rev-parse FETCH_HEAD)
lui git -C "$COPIE" reset -q --hard FETCH_HEAD
lui "$PYTHON" -m py_compile "$COPIE/bot.py" || refuser "le code contient une erreur"
if ! cmp -s "$COPIE/requirements.txt" "$BOT/requirements.txt"; then
  lui "$PYTHON" -m pip install -q -r "$COPIE/requirements.txt" || refuser "bibliothèques non installées"
fi

AVANT=$MAISON/.le-lounge-avant
lui rm -rf "$AVANT"; lui mkdir "$AVANT"
copier "$BOT" "$AVANT"
systemctl stop "$SERVICE"
if copier "$COPIE" "$BOT" && systemctl start "$SERVICE" && tient; then
  echo "$NOUVEAU" > "$ETAT/installee"
  echo "✅ version ${NOUVEAU:0:7} installée"
else
  systemctl stop "$SERVICE" || true
  copier "$AVANT" "$BOT"
  systemctl reset-failed "$SERVICE" || true
  systemctl start "$SERVICE"
  refuser "le bot ne démarre pas, ancienne version remise"
fi
MAJ
} | sudo tee /usr/local/bin/le-lounge-maj >/dev/null
sudo chmod 755 /usr/local/bin/le-lounge-maj

sudo tee /etc/systemd/system/le-lounge-maj.service >/dev/null <<'UNITE'
[Unit]
Description=Mise à jour du bot du Lounge
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/le-lounge-maj
UNITE
sudo tee /etc/systemd/system/le-lounge-maj.timer >/dev/null <<'UNITE'
[Unit]
Description=Vérifie les mises à jour du bot du Lounge

[Timer]
OnBootSec=2min
OnUnitInactiveSec=2min

[Install]
WantedBy=timers.target
UNITE
sudo systemctl daemon-reload

echo "4/4 Première mise à jour (environ 30 secondes)…"
if sudo /usr/local/bin/le-lounge-maj; then
  sudo systemctl enable -q --now le-lounge-maj.timer
  sudo systemctl start le-lounge-maj.service
  echo "✅ Terminé : les prochaines mises à jour s'installeront toutes seules."
else
  stop "La mise à jour a échoué. Copie-colle tout ce qui est affiché ici à Claude."
fi
