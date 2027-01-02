#!/bin/sh
# 本脚本为实验复现用；ADB_SERIAL/X3_HOST/X3_SSH_KEY 可用环境变量覆盖（默认 192.168.1.13 / /tmp/x3_ssh_key）。
# x3-l2offload - EXPERIMENT ONLY (not shipped in M3d; no throughput gain measured).
# Maintains tc flower L2 rules (PPE L2 bridge FOE) for LAN -> WiFi traffic.
# See patches/kernel/README.md / reports (L2 offload negative result) for the negative result and details.
TC=/usr/sbin/tc
ING=eth0
SRC_FILE=/etc/x3-l2-sources
STATE=/tmp/x3-l2offload.state
CLIENTS=/tmp/x3-l2offload.clients
SRCS=/tmp/x3-l2offload.srcs
ERR=/tmp/x3-l2offload.err
MODDIR=/lib/modules/$(uname -r)

log() {
	logger -t x3-l2offload "$*" 2>/dev/null
	[ -n "$X3_L2_DEBUG" ] && echo "x3-l2offload: $*" >&2
}

load_modules() {
	for m in act_mirred cls_flower sch_ingress; do
		[ -d "/sys/module/$m" ] && continue
		[ -f "$MODDIR/$m.ko" ] || { log "missing module $m"; return 1; }
		insmod "$MODDIR/$m.ko" 2>/dev/null || {
			[ -d "/sys/module/$m" ] || { log "insmod $m failed"; return 1; }
		}
	done
	return 0
}

build_rules() {
	: > "$CLIENTS"
	for ap in phy1-ap0 phy0-ap0; do
		[ -d "/sys/class/net/$ap" ] || continue
		iw dev "$ap" station dump 2>/dev/null | awk -v ap="$ap" '
			/^Station / { print tolower($2), ap }' >> "$CLIENTS"
	done
	{
		ip neigh show dev br-lan 2>/dev/null | awk '
			{ for (i = 1; i <= NF; i++) if ($i == "lladdr") { print tolower($(i+1)); break } }'
		if [ -f "$SRC_FILE" ]; then
			sed -e 's/#.*//' -e 's/[[:space:]]//g' "$SRC_FILE" | grep -v '^$'
		fi
	} | awk -v re="$mac_re" '$0 ~ re' | sort -u > "$SRCS"

	awk -v re="$mac_re" '
		BEGIN { n = 0 }
		NR == FNR { if ($0 ~ re) src[$0] = 1; next }
		NF == 2 { c[n] = $1; a[n] = $2; isc[$1] = 1; n++ }
		END {
			for (i = 0; i < n; i++)
				for (s in src)
					if (s != c[i] && !(s in isc))
						print s, c[i], a[i]
		}' "$SRCS" "$CLIENTS" | sort -u
}

apply_rules() {
	new="$1"
	old=$(cat "$STATE" 2>/dev/null)
	[ "$new" = "$old" ] && return 0

	"$TC" qdisc del dev "$ING" clsact 2>/dev/null
	if [ -z "$new" ]; then
		: > "$STATE"
		[ -n "$old" ] && log "no L2 rules (no associated clients / LAN sources)"
		return 0
	fi
	if ! "$TC" qdisc add dev "$ING" clsact 2>"$ERR"; then
		log "clsact add on $ING failed: $(tr '\n' ' ' < "$ERR")"
		: > "$STATE"
		return 1
	fi

	pref=1
	n=0
	fail=0
	while read -r s c ap; do
		[ -n "$s" ] || continue
		if "$TC" filter add dev "$ING" ingress protocol all pref "$pref" \
			flower indev "$ING" skip_sw src_mac "$s" dst_mac "$c" \
			action mirred egress redirect dev "$ap" 2>"$ERR"; then
			n=$((n + 1))
		else
			fail=$((fail + 1))
			log "filter $s -> $c @ $ap failed: $(tr '\n' ' ' < "$ERR")"
		fi
		pref=$((pref + 1))
	done <<RULES_END
$new
RULES_END
	if [ "$fail" -ne 0 ]; then
		"$TC" qdisc del dev "$ING" clsact 2>/dev/null
		: > "$STATE"
		return 1
	fi
	printf '%s\n' "$new" > "$STATE"
	log "installed $n L2 offload rules"
	return 0
}

cleanup() {
	"$TC" qdisc del dev "$ING" clsact 2>/dev/null
	rm -f "$STATE" "$CLIENTS" "$SRCS" "$ERR"
}

mac_re='^[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]$'

trap 'cleanup; exit 0' INT TERM
cleanup

while :; do
	if [ -d "/sys/class/net/$ING" ] && [ -x "$TC" ] && load_modules; then
		rules=$(build_rules)
		apply_rules "$rules" || sleep 5
	fi
	sleep 2
done
