#!/usr/bin/ucode
// x3-offloadd - automatic hardware flow offload for X3 AP-bridge traffic
//
// EN7523 (X3) forwards a flow in hardware only after a matching IPv4 5-tuple
// FoE entry is bound.  The airoha_ppe driver binds entries for flows that come
// from tc-flower (or nft flowtable) offload, but plain bridged AP traffic is
// never classified, so internet traffic from Wi-Fi clients stays on the CPU
// path (~150 Mbps) instead of the ~900 Mbps the PPE can do.
//
// This daemon learns the 5-tuples itself:
//
//   * sniff the LAN uplink (eth0) with an AF_PACKET socket - frames arriving
//     there are the WAN -> LAN (downlink) direction of the bridge,
//   * for every IPv4 TCP flow whose destination MAC is a station associated
//     with one of our AP interfaces, count the bytes that still cross the CPU,
//   * once a flow has moved THRESHOLD bytes, install a tc-flower rule
//     (src/dst MAC + 5-tuple + mirred egress redirect to the AP interface);
//     the driver binds the FoE entry on the next CPU frame and the PPE then
//     forwards the rest of the flow in hardware,
//   * keep each rule for RULE_TTL seconds, then delete it and re-arm it on the
//     next CPU frame if the flow is still alive (a rule that is bound in
//     hardware never sees CPU packets, so there is no cheaper liveness signal;
//     the hardware FoE entry itself ages out after ~60 s of silence anyway),
//   * delete rules when the station disconnects/roams or the daemon stops.
//
// Scope and limitations (by design, documented in M3_acceptance.md):
//   * IPv4 TCP only - EN7523 64-byte FoE entries only fit IPv4 5T (HNAPT);
//     IPv6, UDP and short flows stay on the CPU path.
//   * Downlink only (eth0 -> AP).  The uplink direction has no tc ingress hook
//     on the AP netdev; its CPU path is fast enough for the 200 Mbps uplink.
//   * A flow must move THRESHOLD bytes on the CPU before it is offloaded, so
//     the first ~10-20 ms of a flow run at CPU speed.

'use strict';

import * as fs from 'fs';

const TC = '/usr/sbin/tc';
const IW = '/usr/sbin/iw';
const IFACE = 'eth0';

const PREF_FIRST = 200;		// tc filter pref range owned by this daemon
const PREF_LAST = 247;		// 48 rule slots
const THRESHOLD = 262144;	// bytes a flow must move on the CPU before offload
const RULE_TTL = 60;		// seconds a bound rule is kept before re-arming
const FLOW_GC = 300;		// seconds without packets before state is dropped
const MAX_FLOWS = 2048;		// flow state table cap
const SHORT_GC = 60;		// seconds without packets before a non-bulk flow is dropped
const TICK_MS = 250;		// poll timeout
const STA_INTERVAL = 10;	// station table refresh interval
const RETRY_AFTER = 20;		// seconds before retrying a failed rule add
const MAX_TRIES = 3;		// failed adds before a flow is given up
/* Only offload when a station has at least MIN_FLOWS bulk flows in flight.
 * Measured on M3i: a single offloaded internet stream collapses (88-280 Mbps
 * vs 324-404 Mbps on the CPU path), while 4-8 parallel streams reach 712-1027
 * Mbps (CPU path: 482-485).  Gating keeps single-stream traffic on the CPU
 * path (no regression) and offloads multi-stream transfers (speed tests). */
let MIN_FLOWS = 2;		// ARGV[0] overrides (testing)
/* A flow counts toward the gate only while CPU frames were seen within
 * ACTIVE_WINDOW seconds.  Offloaded flows stop producing CPU frames, so a
 * multi-flow burst is re-armed every ACTIVE_WINDOW seconds (rules are dropped
 * when the station drops below MIN_FLOWS, the frames come back to the CPU and
 * the rules are re-installed on the next tick).  This keeps the gate honest:
 * an ended flow (and a lone remaining flow) can never keep the station above
 * MIN_FLOWS. */
const ACTIVE_WINDOW = 20;
const LOG_INTERVAL = 120;	// periodic state summary interval

let sta_raw = {};		// raw 6-byte station MAC -> AP interface
let sta_ts = 0;
let aps = [];
let flows = {};			// flow key -> state
let flow_count = 0;
let pref_owner = {};		// pref -> flow key
let stopping = false;
let n_add = 0, n_del = 0, n_fail = 0;
let log_ts = 0;

/* ------------------------------------------------------------------ */
/* helpers                                                             */
/* ------------------------------------------------------------------ */

let last_now = 0;
function now() {
	/* monotonic: the wall clock can jump (no RTC; NTP corrects after boot) */
	let s = fs.readfile('/proc/uptime', 64) ?? '';
	let m = match(s, /^([0-9]+)/);
	if (m) {
		last_now = int(m[1]);
		return last_now;
	}
	return last_now;	/* keep monotonic if /proc/uptime is unreadable */
}

function log(msg) {
	warn('x3-offloadd[' + now() + ']: ' + msg + '\n');
}

// Run a command through the shell and collect its output and exit status.
function run(cmd) {
	let p = fs.popen(cmd, 'r');
	if (!p)
		return { out: '', rc: -1 };
	let out = '';
	for (let i = 0; i < 32; i++) {
		let chunk = p.read(8192);
		if (!chunk || !length(chunk))
			break;
		out += chunk;
	}
	let rc = p.close();
	if (type(rc) != 'int')
		rc = -1;
	return { out: out, rc: rc };
}

function hex2(b) {
	return substr('0123456789abcdef', (b >> 4) & 15, 1) +
	       substr('0123456789abcdef', b & 15, 1);
}

function mac_at(s, off) {
	let o = '';
	for (let i = 0; i < 6; i++) {
		o += hex2(ord(s, off + i));
		if (i < 5)
			o += ':';
	}
	return o;
}

function raw_mac(s) {
	/* hexdec() decodes pairs of hex digits to a byte string, skipping ':' */
	return hexdec(s, ':');
}

function ip4_at(s, off) {
	return sprintf('%d.%d.%d.%d', ord(s, off), ord(s, off + 1),
		       ord(s, off + 2), ord(s, off + 3));
}

/* ------------------------------------------------------------------ */
/* station table                                                       */
/* ------------------------------------------------------------------ */

function refresh_sta(t) {
	sta_ts = t;
	let list = [];
	let cur = null;
	let r = run(IW + ' dev');
	if (r.rc != 0 || !length(r.out))
		return;		/* iw hiccup: keep the previous station table */
	for (let line in split(r.out, '\n')) {
		let m = match(line, /^[ \t]*Interface[ \t]+([^ \t]+)/);
		if (m) {
			cur = m[1];
			continue;
		}
		if (cur && match(line, /^[ \t]*type[ \t]+AP[ \t]*$/))
			push(list, cur);
	}
	let map = {};
	for (let ap in list) {
		let s = run(IW + ' dev ' + ap + ' station dump');
		if (s.rc != 0) {
			/* keep this AP's previous stations instead of dropping them */
			for (let k in keys(sta_raw))
				if (sta_raw[k] == ap)
					map[k] = ap;
			continue;
		}
		for (let line in split(s.out, '\n')) {
			let m = match(line, /^Station[ \t]+([0-9a-fA-F:]+)/);
			if (m && length(m[1]) == 17)
				map[hexenc(raw_mac(lc(m[1])))] = ap;
		}
	}
	if (join(',', list) != join(',', aps)) {
		aps = list;
		log('AP interfaces: ' + join(',', aps));
	}
	sta_raw = map;
}

/* ------------------------------------------------------------------ */
/* tc rules                                                            */
/* ------------------------------------------------------------------ */

function alloc_pref() {
	for (let p = PREF_FIRST; p <= PREF_LAST; p++)
		if (pref_owner['' + p] == null)
			return p;
	return -1;
}

function evict_one(t) {
	let victim = null;
	for (let key in keys(flows)) {
		let fl = flows[key];
		if (!fl.installed)
			continue;
		if (victim == null || fl.last < victim.last)
			victim = fl;
	}
	/* only drop a rule that has not been seen on the CPU for a while */
	if (victim != null && t - victim.last >= 10) {
		delete_rule(victim, t, 'evict');
		return !victim.installed;
	}
	return false;
}

function install_rule(fl, t) {
	let pref = alloc_pref();
	if (pref < 0) {
		if (!evict_one(t))
			return false;
		pref = alloc_pref();
		if (pref < 0)
			return false;
	}
	let cmd = TC + ' filter add dev ' + IFACE + ' ingress protocol ip pref ' + pref +
		  ' flower indev ' + IFACE + ' skip_sw' +
		  ' src_mac ' + fl.smac + ' dst_mac ' + fl.dmac +
		  ' ip_proto tcp src_ip ' + fl.sip + ' dst_ip ' + fl.dip +
		  ' src_port ' + fl.sport + ' dst_port ' + fl.dport +
		  ' action mirred egress redirect dev ' + fl.ap + ' 2>&1';
	let r = run(cmd);
	if (r.rc != 0) {
		/* a stale filter may still own the pref: drop it and retry once */
		run(TC + ' filter del dev ' + IFACE + ' ingress pref ' + pref + ' 2>/dev/null');
		r = run(cmd);
	}
	if (r.rc != 0) {
		fl.tries++;
		fl.next_try = t + RETRY_AFTER;
		n_fail++;
		log('add pref=' + pref + ' failed rc=' + r.rc + ': ' +
		    substr(trim(r.out), 0, 160));
		if (fl.tries >= MAX_TRIES)
			fl.dead = true;
		return false;
	}
	fl.pref = pref;
	fl.installed = true;
	fl.exp = t + RULE_TTL;
	fl.tries = 0;
	pref_owner['' + pref] = fl.key;
	n_add++;
	log('add pref=' + pref + ' ' + fl.sip + ':' + fl.sport + ' -> ' +
	    fl.dip + ':' + fl.dport + ' via ' + fl.ap + ' after ' +
	    fl.bytes + 'B/' + fl.pkts + 'pkt on cpu');
	return true;
}

function delete_rule(fl, t, why) {
	if (!fl.installed)
		return;
	let pref = fl.pref;
	let r = run(TC + ' filter del dev ' + IFACE + ' ingress pref ' + pref + ' 2>&1');
	if (r.rc != 0 && !match(r.out, /No such file/)) {
		/* keep tracking the filter and retry in a moment */
		if (!fl.delfail)
			log('del pref=' + pref + ' failed rc=' + r.rc + ': ' +
			    substr(trim(r.out), 0, 120));
		fl.delfail = true;
		fl.exp = t + 2;
		return;
	}
	fl.delfail = false;
	fl.installed = false;
	fl.pref = -1;
	delete pref_owner['' + pref];
	n_del++;
	log('del pref=' + pref + ' (' + why + ') ' + fl.sip + ':' + fl.sport +
	    ' -> ' + fl.dip + ':' + fl.dport);
}

function cleanup(t, why) {
	for (let key in keys(flows)) {
		let fl = flows[key];
		if (fl.installed)
			delete_rule(fl, t, why);
	}
}

/* ------------------------------------------------------------------ */
/* packet path                                                         */
/* ------------------------------------------------------------------ */

function handle_frame(f, t) {
	let n = length(f);
	if (n < 54)
		return;
	/* Ethernet II, untagged IPv4 only (the LAN side of the bridge) */
	if (ord(f, 12) != 0x08 || ord(f, 13) != 0x00)
		return;
	let ap = sta_raw[hexenc(substr(f, 0, 6))];
	if (!ap)
		return;
	let ihl = ord(f, 14) & 15;
	if (ihl < 5)
		return;
	/* TCP only; fragments and non-TCP stay on the CPU path */
	if (ord(f, 23) != 6)
		return;
	if (((ord(f, 20) << 8) | ord(f, 21)) & 0x3fff)
		return;
	let l4 = 14 + ihl * 4;
	if (n < l4 + 4)
		return;

	/* key = source MAC + IPv4 5-tuple: a gateway MAC change starts a new flow
	 * (the old rule, which matches the old src_mac, then ages out).  The key
	 * is hex-encoded on purpose: ucode object keys are C strings, so raw
	 * header bytes containing 0x00 (e.g. sport 80 = 00 50, IPs with a zero
	 * octet) would truncate and merge unrelated flows. */
	let key = hexenc(substr(f, 6, 6)) + hexenc(substr(f, 26, 8)) +
		  hexenc(substr(f, l4, 4));
	let fl = flows[key];
	if (fl) {
		fl.bytes += (ord(f, 16) << 8) | ord(f, 17);
		fl.pkts++;
		fl.last = t;
		if (fl.ap != ap) {
			if (fl.installed)
				delete_rule(fl, t, 'roamed');
			fl.ap = ap;
		}
		return;
	}

	if (flow_count >= MAX_FLOWS)
		return;
	let l4b = ord(f, l4) * 256 + ord(f, l4 + 1);
	fl = {
		key: key,
		sip: ip4_at(f, 26),
		dip: ip4_at(f, 30),
		sport: l4b,
		dport: ord(f, l4 + 2) * 256 + ord(f, l4 + 3),
		smac: mac_at(f, 6),
		dmac: mac_at(f, 0),
		ap: ap,
		bytes: (ord(f, 16) << 8) | ord(f, 17),
		pkts: 1,
		first: t,
		last: t,
		pref: -1,
		installed: false,
		exp: 0,
		tries: 0,
		next_try: 0,
		dead: false
	};
	flows[key] = fl;
	flow_count++;
}

/* ------------------------------------------------------------------ */
/* periodic housekeeping                                               */
/* ------------------------------------------------------------------ */

/* Offload rules are armed per station, not per flow: a flow is only offloaded
 * when its station has at least MIN_FLOWS bulk flows, and rules are dropped
 * again when the station falls below that (the remaining flow returns to the
 * CPU path and keeps working).
 */
function offload_pass(t) {
	let bulk = {};
	for (let key in keys(flows)) {
		let f = flows[key];
		if (f.dead || f.bytes < THRESHOLD)
			continue;
		if (t - f.last > ACTIVE_WINDOW)
			continue;
		bulk[f.dmac] = (bulk[f.dmac] ?? 0) + 1;
	}
	for (let key in keys(flows)) {
		let f = flows[key];
		if (f.dead || f.bytes < THRESHOLD)
			continue;
		let n = bulk[f.dmac] ?? 0;
		if (f.installed) {
			if (n < MIN_FLOWS)
				delete_rule(f, t, 'below min flows');
		} else if (n > 0 && n >= MIN_FLOWS && t - f.last <= ACTIVE_WINDOW &&
			   t >= f.next_try) {
			install_rule(f, t);
		}
	}
}

function tick(t) {
	if (t - sta_ts >= STA_INTERVAL) {
		refresh_sta(t);
		for (let key in keys(flows)) {
			let fl = flows[key];
			let ap = sta_raw[hexenc(raw_mac(fl.dmac))];
			if (!ap) {
				if (fl.installed) {
					delete_rule(fl, t, 'station gone');
					if (fl.installed)
						continue;	/* tc del failed: retry */
				}
				delete flows[key];
				flow_count--;
			} else if (ap != fl.ap) {
				if (fl.installed)
					delete_rule(fl, t, 'roamed');
				fl.ap = ap;
			}
		}
	}

	offload_pass(t);

	for (let key in keys(flows)) {
		let fl = flows[key];
		if (fl.installed) {
			if (t >= fl.exp)
				delete_rule(fl, t, 'ttl');
		} else if (t - fl.last >
			   (fl.bytes < THRESHOLD ? SHORT_GC : FLOW_GC)) {
			delete flows[key];
			flow_count--;
		}
	}

	if (t - log_ts >= LOG_INTERVAL) {
		log_ts = t;
		let inst = 0;
		for (let p in keys(pref_owner))
			inst++;
		if (inst || flow_count)
			log('state flows=' + flow_count + ' rules=' + inst +
			    ' add=' + n_add + ' del=' + n_del + ' fail=' + n_fail);
	}
}

/* ------------------------------------------------------------------ */
/* setup / teardown / main                                             */
/* ------------------------------------------------------------------ */

function setup(t) {
	run('insmod act_mirred 2>/dev/null');
	run('insmod cls_flower 2>/dev/null');
	run('insmod sch_ingress 2>/dev/null');
	run(TC + ' qdisc add dev ' + IFACE + ' clsact 2>/dev/null');
	/* drop stale rules left behind by an unclean shutdown */
	for (let p = PREF_FIRST; p <= PREF_LAST; p++)
		run(TC + ' filter del dev ' + IFACE + ' ingress pref ' + p + ' 2>/dev/null');
	refresh_sta(t);
}

function main() {
	let sock;
	try {
		sock = require('socket');
	} catch (e) {
		log('cannot load socket module: ' + e);
		exit(1);
	}
	setup(now());
	let s = sock.create(17, 3, 0);
	if (!s) {
		log('AF_PACKET socket create failed');
		exit(1);
	}
	try {
		s.bind({ family: 17, protocol: 3, interface: IFACE,
			 address: '00:00:00:00:00:00' });
		/* Big capture buffer: a 10-40k pps burst must not overflow the tap
		 * while the daemon is inside an iw/tc fork (needs CAP_NET_ADMIN;
		 * falls back to SO_RCVBUF if the force variant is not permitted). */
		if (!s.setopt(sock.SOL_SOCKET, sock.SO_RCVBUFFORCE, 8 * 1024 * 1024))
			s.setopt(sock.SOL_SOCKET, sock.SO_RCVBUF, 4 * 1024 * 1024);
	} catch (e) {
		log('cannot bind AF_PACKET to ' + IFACE + ': ' + e);
		exit(1);
	}
	signal('TERM', function(sig) { stopping = true; });
	signal('INT', function(sig) { stopping = true; });
	signal('HUP', 'ignore');
	if (ARGV[0] != null && ARGV[0] != '')
		MIN_FLOWS = int(ARGV[0]);
	log('start iface=' + IFACE + ' aps=' + join(',', aps) +
	    ' pref=' + PREF_FIRST + '-' + PREF_LAST + ' threshold=' + THRESHOLD +
	    ' ttl=' + RULE_TTL + ' min_flows=' + MIN_FLOWS);
	let last_tick = 0;
	let t = now();
	while (!stopping) {
		let ev = sock.poll(TICK_MS, s);
		t = now();
		if (ev && length(ev) && (ev[0][1] & sock.POLLIN)) {
			for (let i = 0; i < 32; i++) {
				let f = s.recv(2048);
				if (!f || !length(f))
					break;
				handle_frame(f, t);
				let ev2 = sock.poll(0, s);
				if (!ev2 || !length(ev2) || !(ev2[0][1] & sock.POLLIN))
					break;
			}
		}
		t = now();
		/* tick at most once per second: it walks the whole flow table and
		 * runs popen()s, so running it per 32-frame batch would dominate
		 * the CPU path at high pps. */
		if (t != last_tick) {
			last_tick = t;
			tick(t);
		}
	}
	cleanup(now(), 'shutdown');
	log('stop (add=' + n_add + ' del=' + n_del + ' fail=' + n_fail + ')');
}

main();
