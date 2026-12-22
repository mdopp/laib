#!/bin/sh
# File Browser's start (the container's Exec, under tini): its accounts in
# step, then File Browser itself.
#
# Who sees what (owner 2026-11-29: „neue Konten sehen nur ihren Ordner plus
# den gemeinsamen“). The private part of the share is personen/<login> (each
# person's own folder), photos/<login> (Immich's library per person) and a
# top-level folder named like a login, as Samba holds it (samba-accounts.sh);
# everything else, photos/shared among it, is the household's. File Browser
# gives a user one scope and refuses a symlink out of it, so every account
# keeps the scope / and File Browser's rules hide the private part instead:
#   global:   deny ^/(personen|photos)/, allow ^/photos/shared(/|$), deny
#             (?i)^/(\.stversions|<login>|<login>…)(/|$)
#   a person: allow (?i)^/((personen|photos)/)?<login>(/|$)
#   an admin: allow what the global rules deny   (File Browser's admin and the
#             LLDAP admins keep the whole tree)
# The global deny holds for an account made at its first visit too, before any
# rule of its own: it sees the household's folders and nobody's private one.
# So that a person's own folder is there at the first visit, the members
# (samba-members.py's list, the LLDAP family and admins) get their account and
# folder here, before they come; when the list changes File Browser stops and
# systemd starts it again (Restart=always), the new person in.
#
# File Browser's CLI takes the database while File Browser is not running, so
# all of this runs before it. Idempotent: a rule only changes when it is not
# the one wanted. What it found ends in $STATUS ("<who> admin|eigen|offen"),
# file-share-check.py's: an "offen" is an account whose rule did not hold.
#
# Environment: FB_USER_HEADER, FILEBROWSER_ADMIN_USER, FB_DATABASE, SRV, ACCOUNTS_DIR, STATUS,
# INIT (the image's /init.sh), TICK.
DB=${FB_DATABASE:-/database/filebrowser.db}
SRV=${SRV:-/srv}
D=${ACCOUNTS_DIR:-/samba-accounts}
STATUS=${STATUS:-/laib-check/filebrowser}
INIT=${INIT:-/init.sh}
TICK=${TICK:-60}
OURS='^/(personen|photos)/'
SHARED='^/photos/shared(/|$)'

fb() { filebrowser "$@" 2>/dev/null; }
name() { case $1 in "" | [!a-z0-9]* | *[!a-z0-9._-]*) return 1 ;; esac; [ ${#1} -le 32 ]; }
listed() { [ -f "$D/$1" ] && grep -qxF -- "$2" "$D/$1"; }
regex() { echo "$1" | sed 's/\./\\./g'; }
password() { tr -dc A-Za-z0-9 </dev/urandom | head -c 32; }

# ours <user|"">: our rules of a user (or the global ones), "<index> allow|deny <regex>" each
ours() {
	fb rules ls ${1:+--username=$1} | awk -F'\t' '
		/^\([0-9]+\) (Allow|Disallow) Regex:/ && (index($2, "^/(personen|photos)/") == 1 || index($2, "^/photos/shared") == 1 || index($2, "(?i)^/(") == 1) {
			i = substr($1, 2, index($1, ")") - 2); print i, ($1 ~ /Disallow/ ? "deny" : "allow"), $2 }'
}

# want <user|""> <"allow|deny regex" lines>: our rules become exactly these
want() {
	have=$(ours "$1") || return
	[ "$(echo "$have" | cut -d' ' -f2-)" = "$2" ] && return
	for i in $(echo "$have" | cut -d' ' -f1 | sort -rn); do
		fb rules rm ${1:+--username=$1} --index="$i" "$i" >/dev/null || return
	done
	echo "$2" | while read -r kind re; do
		if [ "$kind" = allow ]; then fb rules add ${1:+--username=$1} --regex --allow "$re"; else fb rules add ${1:+--username=$1} --regex "$re"; fi >/dev/null || exit 1
	done
}

# users: "<name> <admin true|false>" of every account
users() { fb users ls | awk 'NR > 1 && $1 ~ /^[0-9]+$/ { print $2, $8 }'; }

# proxy login behind Authelia (#231): set on every start, so an older database is switched too;
# when it cannot be set, File Browser does not start
[ -n "$FB_USER_HEADER" ] || { echo "File Browser: FB_USER_HEADER is empty, not started" >&2; exit 1; }
if [ -f "$DB" ]; then fb config set --auth.method=proxy --auth.header="$FB_USER_HEADER"; else fb config init --auth.method=proxy --auth.header="$FB_USER_HEADER"; fi >/dev/null ||
	{ echo "File Browser: proxy login not set, not started" >&2; exit 1; }

konten() {
	# FILEBROWSER_ADMIN_USER (an LLDAP account) is File Browser's admin, as ServiceBay's post-deploy
	# made it; its random password is locked, the login stays Authelia's
	if [ -n "$FILEBROWSER_ADMIN_USER" ]; then
		fb users update "$FILEBROWSER_ADMIN_USER" --perm.admin >/dev/null ||
			fb users add "$FILEBROWSER_ADMIN_USER" "$(password)" --perm.admin --lockPassword >/dev/null ||
			echo "File Browser: no admin $FILEBROWSER_ADMIN_USER" >&2
	fi
	# every login there is or was (personen/ keeps the folder of who left)
	logins=$({ cat "$D/members"; echo "$FILEBROWSER_ADMIN_USER"; ls "$SRV/personen"; } 2>/dev/null | sort -u | while read -r n; do name "$n" && printf '|%s' "$(regex "$n")"; done)
	named="(?i)^/(\.stversions$logins)(/|\$)"
	if want "" "deny $OURS
allow $SHARED
deny $named"; then echo "* eigen"; else echo "* offen"; fi
	known=$(users)
	[ -f "$D/members" ] && while read -r n; do
		name "$n" || continue
		echo "$known" | cut -d' ' -f1 | grep -qxF -- "$n" ||
			fb users add "$n" "$(password)" --lockPassword --perm.execute=false >/dev/null ||
			echo "File Browser: no account for $n" >&2
	done <"$D/members"
	users | while read -r n adm; do
		if ! name "$n"; then echo "$n eigen"; continue; fi   # not a login: the global rules alone, no folder
		mkdir -p "$SRV/personen/$n" || { echo "$n offen"; continue; }
		if [ "$adm" = true ] || listed admins "$n"; then
			want "$n" "allow $OURS
allow $named" && echo "$n admin" || echo "$n offen"
		else
			want "$n" "allow (?i)^/((personen|photos)/)?$(regex "$n")(/|\$)" && echo "$n eigen" || echo "$n offen"
		fi
	done
}

mkdir -p "$(dirname "$STATUS")"
konten >"$STATUS.tmp" && mv "$STATUS.tmp" "$STATUS"
grep -qs ' offen$' "$STATUS" && echo "File Browser: an account's rule did not hold, see $STATUS" >&2

snap() { cat "$D/members" "$D/admins" 2>/dev/null; }
was=$(snap)
"$INIT" &
pid=$!
trap 'kill -TERM $pid 2>/dev/null; wait $pid; exit 0' TERM INT
while kill -0 $pid 2>/dev/null; do
	sleep "$TICK" & wait $!
	[ "$(snap)" = "$was" ] && continue
	echo "File Browser: the members changed, starting again for their accounts" >&2
	kill -TERM $pid; wait $pid; exit 0
done
wait $pid
