// x3-offloadd — 雷神 X3 (EN7523) 互联网下行自动硬件 offload 守护（C 版，M6 v6.5）
//
// 嗅探 eth0（AF_PACKET, SO_RCVBUFFORCE）→ 识别 IPv4/IPv6 TCP/UDP 下行流（5 元组）→
// 按目的 MAC 映射到无线 STA 所在 AP → 累计字节；达到门控条件后用 tc-flower 规则
// 把流绑到 PPE 硬件转发表（FOE）：
//   TCP：min_tcp（默认 1）条「bulk 且 20s 内有 CPU 帧」的流即卸载（支持单流卸载）。
//        默认开启 single=1 防坍缩守卫：仅当某 STA 只有 1 条已安装 TCP 流、曾达峰值
//        >=280 Mbps 且速率连续 >=collapse_secs（默认 3）秒低于 collapse_mbps
//        （默认 120）时才删规则回退 CPU 并进入冷却 cooldown_secs（默认 60s）；冷却期内若 CPU
//        吞吐恢复 >=180 Mbps 连续 2s 会自动解锁重装（重装后有 12s 最小硬件驻留期，防循环抖装）。
//   UDP：任一 bulk UDP 流即可卸载（min_udp=1）。
// 已安装规则保持至 TTL（60s）刷新（不因 CPU 帧为空而删，避免自残重装抖动），STA
// 离线/漫游/服务退出时清理；每条规则使用专属 handle (0x100+(pref-200))，启动/退出
// 只删除本守护 handle 的规则（绝不影响外部同 pref 的其它 handle 规则）。
//
// 编译: arm-openwrt-linux-muslgnueabi-gcc -Os -static -o x3-offloadd x3-offloadd.c
//
// 升级/遗留规则策略（v6.6）：
// - 本守护只安装、对账、清理带自有 handle (0x100..0x12f，对应 pref 200..247) 的规则；
//   绝不删除外部规则或旧版（<=v6.4）无显式 handle 的遗留规则。
// - 若 pref 200..247 内某些 pref 被外部/旧版规则占用（协议不符、同类冲突、EEXIST 等），
//   守护将该 pref 临时标记跳过（20s）并自动尝试其它空闲 pref（通常 1s 内装到其它 pref）。
// - 从 <=v6.4 升级时请先正常停止旧守护（/etc/init.d/x3-offloadd stop）或重启设备，即可清空旧版规则。
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <net/if.h>
#include <limits.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <sys/file.h>
#include <sys/time.h>
#include <syslog.h>
#include <time.h>
#include <unistd.h>

#define IFACE "eth0"
#define TC_PATH "/usr/sbin/tc"
#define IW_PATH "/usr/sbin/iw"
#define PREF_FIRST 200
#define PREF_LAST 247
#define PREF_COUNT (PREF_LAST - PREF_FIRST + 1)
#define THRESHOLD 262144ULL      /* 256 KiB */
#define RULE_TTL 60
#define ACTIVE_WINDOW 20
#define FLOW_GC 300
#define SHORT_GC 5      /* non-bulk candidate retention (anti table-fill) */
#define MIN_TCP_DEFAULT 1
#define MIN_UDP 1
#define TICK_MS 200
#define STA_INTERVAL 10
#define LOG_INTERVAL 120
#define MAX_FLOWS 2048
#define MAX_TRIES 3
#define RETRY_AFTER 20
#define FULL_RETRY_AFTER 300   /* long backoff after 3 failed add attempts */
#define MAX_STA 256
#define CONF_PATH "/etc/x3-offloadd.conf"
#define GUARD_MIN_MBPS 120
#define GUARD_SECS_DEFAULT 3
#define GUARD_PEAK_MBPS 280
#define GUARD_COOLDOWN_DEFAULT 60  /* base cool-down after a rate-low eject */
#define GUARD_REARM_SECS 12       /* minimum hardware residency after a guard reinstall */
#define MAX_APS 16                /* room for 8 fresh + grace APs */
#define UNLOCK_MBPS 180           /* CPU recovery rate that lifts the cool-down */
#define UNLOCK_SECS 2             /* ... after this many consecutive seconds */
#define HBUCKETS 8192
#define DAEMON_VERSION "6.6"
#define AP_GRACE_REFRESHES 3    /* keep a missing AP's stations for <=3*10s */
#define CMD_TIMEOUT_MS 3000     /* hard cap for any tc/iw child process */
#define CMD_OUT_MAX (256 * 1024) /* capture buffer cap (per command) */

static int min_tcp = MIN_TCP_DEFAULT;
static int min_udp = MIN_UDP;
static volatile sig_atomic_t stopping;

struct sta { uint8_t mac[6]; char ap[IFNAMSIZ]; uint64_t rx_bytes; int rx_ts; int sig; };
static struct sta sta[MAX_STA];
static int nsta;

struct flow {
	bool used, installed, delfail;
	bool was_guard;                    /* currently/last known in rate-low cooldown path */
	uint64_t kb_bytes;                 /* cool-down unlock tracking */
	int kb_ts, kb_ok;
	uint8_t smac[6], dmac[6], proto;   /* proto: 6 TCP, 17 UDP */
	int af;                            /* 4 = IPv4, 6 = IPv6 */
	uint32_t sip, dip;                 /* IPv4 network order (af==4) */
	uint8_t s6[16], d6[16];            /* IPv6 addresses (af==6) */
	uint16_t sport, dport;             /* host order */
	char ap[IFNAMSIZ];
	uint64_t bytes;
	uint32_t pkts;
	int first, last;
	int pref;                          /* -1 = none */
	int exp, tries, next_try;
	int rate_peak, low_since, low_prev, no_offload_until;
	int guard_rearm_until;               /* no rate-low ejection before this monotonic ts */
	int chain;
};
static struct flow flows[MAX_FLOWS];
static int flow_count;
static int hash_head[HBUCKETS];
static int pref_owner[PREF_COUNT];
static int pref_bad_until[PREF_COUNT]; /* temporary skip-until timestamp for conflicting prefs */
static int pref_conf_streak; /* consecutive pref conflicts since last success */
static unsigned handle_for_pref(int pref) { return 0x100u + (unsigned)(pref - PREF_FIRST); }
static char ap_list[MAX_APS][IFNAMSIZ];
static int ap_miss[MAX_APS];   /* consecutive refresh_sta calls an AP was absent */
static bool warn_ap_cap, warn_sta_cap;
static int n_aps;
static int sta_ts, log_ts, rec_ts, rate_ts;
static int64_t last_tick_ms;
static volatile sig_atomic_t sig_count; /* incremented on each SIGINT/SIGTERM (2nd signal aborts) */
static volatile sig_atomic_t in_cleanup;
static int cmd_timeout_ms = CMD_TIMEOUT_MS;
static bool single_guard = true;
static int guard_mbps = GUARD_MIN_MBPS;   /* rate threshold for collapse guard */
static int guard_secs = GUARD_SECS_DEFAULT; /* sustained seconds below threshold */
static int guard_cooldown = GUARD_COOLDOWN_DEFAULT; /* seconds a 5-tuple stays on CPU */
static int diag;
static int ipv6_enabled = 1;   /* mirrors kernel param x3_ipv6_offload */
static unsigned long n_add, n_del, n_fail, n_full, n_evict;
static int clsact_owned;
static int g_packet_fd = -1;   /* for PACKET_STATISTICS drops */

/* 64-bit monotonic time: 32-bit long would overflow after 24.85 days of
 * uptime and warp the second-based timers by ~49.7 days. */
static int64_t now_ms(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static int now_s(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (int)ts.tv_sec;
}

/* All daemon messages go to syslog daemon.info via /dev/log: logread then
 * shows the real process name/PID and an appropriate priority (previously
 * stderr made every message daemon.err with a fake "[monotonic-seconds]"
 * prefix inside the text). */
static void logmsg(const char *fmt, ...)
{
	va_list ap;
	char buf[640];

	va_start(ap, fmt);
	vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);
	syslog(LOG_INFO, "%s", buf);
}

/* ---------------- flow table ---------------- */
static uint32_t flow_hash(const struct flow *f)
{
	uint32_t h = 2166136261u;
	const uint8_t *a = f->smac, *b = (const uint8_t *)&f->sip, *c = (const uint8_t *)&f->dip;
	for (int i = 0; i < 6; i++) { h = (h ^ a[i]) * 16777619u; }
	h = (h ^ (uint8_t)f->af) * 16777619u;
	for (int i = 0; i < 6; i++) { h = (h ^ f->dmac[i]) * 16777619u; }
	if (f->af == 6) {
		for (int i = 0; i < 16; i++) { h = (h ^ f->s6[i]) * 16777619u; }
		for (int i = 0; i < 16; i++) { h = (h ^ f->d6[i]) * 16777619u; }
	} else {
		for (int i = 0; i < 4; i++) { h = (h ^ b[i]) * 16777619u; }
		for (int i = 0; i < 4; i++) { h = (h ^ c[i]) * 16777619u; }
	}
	h = (h ^ (uint8_t)(f->sport >> 8)) * 16777619u;
	h = (h ^ (uint8_t)f->sport) * 16777619u;
	h = (h ^ (uint8_t)(f->dport >> 8)) * 16777619u;
	h = (h ^ (uint8_t)f->dport) * 16777619u;
	h = (h ^ f->proto) * 16777619u;
	return h;
}

static bool flow_key_eq(const struct flow *f, const struct flow *k)
{
	if (memcmp(f->smac, k->smac, 6) || memcmp(f->dmac, k->dmac, 6) ||
	    f->af != k->af || f->sport != k->sport || f->dport != k->dport ||
	    f->proto != k->proto)
		return false;
	if (f->af == 6)
		return !memcmp(f->s6, k->s6, 16) && !memcmp(f->d6, k->d6, 16);
	return f->sip == k->sip && f->dip == k->dip;
}

static int flow_find(const struct flow *k)
{
	int i = hash_head[flow_hash(k) & (HBUCKETS - 1)];
	while (i >= 0) {
		if (flow_key_eq(&flows[i], k))
			return i;
		i = flows[i].chain;
	}
	return -1;
}

static int flow_alloc(void)
{
	for (int i = 0; i < MAX_FLOWS; i++)
		if (!flows[i].used)
			return i;
	return -1;
}

static void flow_link(int idx)
{
	uint32_t b = flow_hash(&flows[idx]) & (HBUCKETS - 1);
	flows[idx].chain = hash_head[b];
	hash_head[b] = idx;
}

static void flow_unlink(int idx)
{
	uint32_t b = flow_hash(&flows[idx]) & (HBUCKETS - 1);
	int *pp = &hash_head[b];
	while (*pp >= 0) {
		if (*pp == idx) { *pp = flows[idx].chain; flows[idx].chain = -1; return; }
		pp = &flows[*pp].chain;
	}
}

static void flow_release(int idx)
{
	if (idx < 0 || idx >= MAX_FLOWS || !flows[idx].used)
		return;
	flow_unlink(idx);
	memset(&flows[idx], 0, sizeof(flows[idx]));
	flows[idx].pref = -1;
	flows[idx].chain = -1;
	flow_count--;
}

/* pref_owner[p] is 0 when free, or (flow index + 1) of the owning flow. */
static int alloc_pref(int t)
{
	for (int p = 0; p < PREF_COUNT; p++)
		if (pref_owner[p] == 0 && pref_bad_until[p] <= t)
			return PREF_FIRST + p;
	for (int p = 0; p < PREF_COUNT; p++)
		if (pref_owner[p] == 0)
			return PREF_FIRST + p;	/* all temporarily blocked: fall back */
	return -1;
}

/* ---------------- process helpers ---------------- */
static int64_t g_cleanup_deadline_ms;
/* Spawn argv[0] directly (no /bin/sh).  Capture fd 1 when capture_stdout is
 * true, else fd 2; the other stream goes to /dev/null.  Output is returned in
 * a malloc'd NUL-terminated buffer limited to CMD_OUT_MAX-1 bytes; *truncated
 * is set (and the rest is drained, so the child never blocks on a full pipe
 * or dies of SIGPIPE) when more output followed.  Returns child exit status
 * (0 = success), or -1 on spawn/timeout/wait failure.  Children are killed
 * after CMD_TIMEOUT_MS so a stuck tc/iw can never wedge the daemon. */
static int run_capture(char *const argv[], bool capture_stdout,
		       char **out, size_t *outlen, bool *truncated)
{
	int pfd[2];
	pid_t pid, wr = -1;
	size_t cap = 16384, len = 0;
	char *buf = NULL;
	bool trunc = false, io_err = false, timed_out = false;
	int st = 0;

	if (out) *out = NULL;
	if (outlen) *outlen = 0;
	if (truncated) *truncated = false;

	/* Non-cleanup work must not spawn new children once shutdown is requested. */
	if (stopping && !in_cleanup)
		return -1;

	if (pipe2(pfd, O_CLOEXEC) < 0)
		return -1;
	pid = fork();
	if (pid < 0) {
		close(pfd[0]); close(pfd[1]);
		return -1;
	}
	if (pid == 0) {
		int target = capture_stdout ? 1 : 2;
		int other = capture_stdout ? 2 : 1;
		/* Move pipe write end to an fd >=3 BEFORE any dup2 so a closed
		 * stdin/stdout/stderr (pfd taking 0/1/2) can never be clobbered
		 * by a later dup2(/dev/null) onto another stream. */
		/* Move BOTH pipe-write-end and /dev/null fd to >=10 before any dup2:
		 * open() can return a low free fd (e.g. 2) which dup2(target) would
		 * otherwise overwrite before the second dup2 uses it. */
		int wp = fcntl(pfd[1], F_DUPFD_CLOEXEC, 10);
		int dn = open("/dev/null", O_RDWR | O_CLOEXEC);
		if (dn >= 0 && dn < 10) {
			int d2 = fcntl(dn, F_DUPFD_CLOEXEC, 10);
			close(dn);
			dn = d2;
		}
		/* Close original pipe fds BEFORE creating target (so pfd[0]==target
		 * cannot close the new pipe). wp and dn are >=10 and never collide. */
		close(pfd[0]);
		close(pfd[1]);
		if (dn >= 0) dup2(dn, 0);
		if (wp >= 0) dup2(wp, target);
		if (dn >= 0) dup2(dn, other);
		if (wp >= 0) close(wp);
		if (dn >= 0) close(dn);
		execv(argv[0], argv);
		_exit(127);
	}
	close(pfd[1]);
	if (out) {
		buf = malloc(cap);
		if (!buf) {
			close(pfd[0]);
			kill(pid, SIGKILL);
			while (waitpid(pid, &st, 0) < 0 && errno == EINTR) { }
			return -1;
		}
	}
	{
		int timeout_ms = cmd_timeout_ms > 0 ? cmd_timeout_ms : CMD_TIMEOUT_MS;
		int64_t deadline = now_ms() + timeout_ms;
		bool eof = false;
		while (!eof) {
			int64_t now = now_ms();
			int64_t lim = deadline;
			int left;
			struct pollfd p = { .fd = pfd[0], .events = POLLIN };
			int pr;

			if (sig_count >= 2) { kill(pid, SIGKILL); timed_out = true; break; }
			if (in_cleanup && g_cleanup_deadline_ms && now >= g_cleanup_deadline_ms) {
				kill(pid, SIGKILL);
				timed_out = true;
				break;
			}
			if (g_cleanup_deadline_ms && g_cleanup_deadline_ms < lim)
				lim = g_cleanup_deadline_ms;
			if (now >= deadline || (in_cleanup && g_cleanup_deadline_ms && now >= g_cleanup_deadline_ms)) {
				kill(pid, SIGKILL);
				timed_out = true;
				break;
			}
			left = (int)(lim - now);
			if (left <= 0) {
				kill(pid, SIGKILL);
				timed_out = true;
				break;
			}
			pr = poll(&p, 1, left > 100 ? 100 : left);
			if (pr < 0) {
				if (errno == EINTR) {
					if ((stopping && !in_cleanup) || sig_count >= 2) {
						kill(pid, SIGKILL);
						timed_out = true;
						break;
					}
					continue;
				}
				io_err = true;
				kill(pid, SIGKILL);
				break;
			}
			if (pr == 0)
				continue;
			if (p.revents & POLLNVAL) {
				io_err = true;
				kill(pid, SIGKILL);
				break;
			}
			if (p.revents & (POLLIN | POLLHUP | POLLERR)) {
				char tmp[4096];
				ssize_t r = read(pfd[0], tmp, sizeof(tmp));
				if (r < 0) {
					if (errno == EINTR) continue;
					io_err = true;
					break;
				}
				if (r == 0) { eof = true; break; }
				if (out && !trunc) {
					while (len + (size_t)r + 1 > cap && cap < CMD_OUT_MAX) {
						size_t ncap = cap * 2;
						char *nb;
						if (ncap > CMD_OUT_MAX) ncap = CMD_OUT_MAX;
						nb = realloc(buf, ncap);
						if (!nb) break;
						buf = nb;
						cap = ncap;
					}
					size_t take = (size_t)r;
					if (len + take + 1 > cap) {
						take = cap - len - 1;
						trunc = true;
					}
					if (take > 0) { memcpy(buf + len, tmp, take); len += take; }
				}
			}
		}
	}
	close(pfd[0]);
	{
		int64_t wdead = now_ms() + 500;
		for (;;) {
			wr = waitpid(pid, &st, WNOHANG);
			if (wr == pid) break;
			if (wr < 0) { if (errno == EINTR) continue; break; }
			if (now_ms() >= wdead || (in_cleanup && g_cleanup_deadline_ms && now_ms() >= g_cleanup_deadline_ms + 500)) {
				kill(pid, SIGKILL);
				while (waitpid(pid, &st, 0) < 0 && errno == EINTR) { }
				wr = pid;
				break;
			}
			usleep(2000);
		}
	}
	if (out) {
		if (len + 1 > cap) len = cap - 1;
		buf[len] = 0;
		*out = buf;
		if (outlen) *outlen = len;
	}
	if (truncated) *truncated = trunc;
	if (wr != pid || timed_out || io_err)
		return -1;
	if (WIFEXITED(st)) return WEXITSTATUS(st);
	return 128 + (WIFSIGNALED(st) ? WTERMSIG(st) : 0);
}

/* Run /usr/sbin/tc <args...>, capture stderr (trimmed trailing newlines) into
 * err if non-NULL, discard stdout. */
static int run_tc(int nargs, char **args, char *err, size_t errlen)
{
	char *argv[48];
	int n = 0;
	char *cap = NULL;
	size_t caplen = 0;
	bool tr = false;
	int rc;

	if (nargs >= 47) {
		if (err && errlen)
			err[0] = 0;
		return -1;
	}
	argv[n++] = TC_PATH;
	for (int i = 0; i < nargs; i++)
		argv[n++] = args[i];
	argv[n] = NULL;
	rc = run_capture(argv, false, &cap, &caplen, &tr);
	if (err && errlen) {
		err[0] = 0;
		if (cap && caplen) {
			size_t k = caplen < errlen - 1 ? caplen : errlen - 1;
			memcpy(err, cap, k);
			err[k] = 0;
			for (ssize_t i = (ssize_t)k - 1; i >= 0 && (err[i] == '\n' || err[i] == '\r'); i--)
				err[i] = 0;
		}
	}
	free(cap);
	return rc;
}

/* Run /usr/sbin/tc <args...>, capture stdout into *out. */
static int run_tc_out(char *const args[], char **out, size_t *outlen, bool *truncated)
{
	char *argv[48];
	int n = 0;

	argv[n++] = TC_PATH;
	{
		int k;
		for (k = 0; args[k]; k++) { }
		if (k >= 47) {
			if (out) *out = NULL;
			if (outlen) *outlen = 0;
			if (truncated) *truncated = true;
			return -1;
		}
		for (k = 0; args[k]; k++)
			argv[n++] = args[k];
	}
	argv[n] = NULL;
	return run_capture(argv, true, out, outlen, truncated);
}

/* Run /usr/sbin/iw <args...>, capture stdout into *out. */
static int run_iw_out(char *const args[], char **out, size_t *outlen, bool *truncated)
{
	char *argv[48];
	int n = 0;

	argv[n++] = IW_PATH;
	{
		int k;
		for (k = 0; args[k]; k++) { }
		if (k >= 47) {
			if (out) *out = NULL;
			if (outlen) *outlen = 0;
			if (truncated) *truncated = true;
			return -1;
		}
		for (k = 0; args[k]; k++)
			argv[n++] = args[k];
	}
	argv[n] = NULL;
	return run_capture(argv, true, out, outlen, truncated);
}

/* ---------------- STA / AP table ---------------- */
/* Add an STA entry to the next table, deduplicating by MAC (a STA in a
 * roaming overlap can be reported by two APs; keep the stronger signal) and
 * carrying over the previous rx counter/time from the same MAC+AP. */
static void add_newsta(struct sta *newsta, int *nnew, const struct sta *in,
		       bool from_grace)
{
	struct sta s = *in;

	if (s.rx_ts == 0) {
		for (int k = 0; k < nsta; k++)
			if (!memcmp(sta[k].mac, s.mac, 6) && !strcmp(sta[k].ap, s.ap)) {
				s.rx_bytes = sta[k].rx_bytes;
				s.rx_ts = sta[k].rx_ts;
				break;
			}
	}
	for (int i = 0; i < *nnew; i++) {
		if (memcmp(newsta[i].mac, s.mac, 6))
			continue;
		/* Fresh data always wins over grace-carried old AP entries: never
		 * overwrite a station that is already on a currently-known AP with
		 * a stale stronger-signal record from a missing grace AP. */
		if (from_grace)
			return;
		if (s.sig > newsta[i].sig)
			newsta[i] = s;
		return;
	}
	if (*nnew < MAX_STA)
		newsta[(*nnew)++] = s;
	else if (!warn_sta_cap) {
		warn_sta_cap = true;
		logmsg("warning: station table full (%d); extra stations ignored", MAX_STA);
	}
}

/* Parse the "Interface <name> ... type AP" blocks of `iw dev` output. */
static void build_aps(char *buf, char aps[MAX_APS][IFNAMSIZ], int *naps)
{
	char *save = NULL, cur[IFNAMSIZ];
	bool have = false, is_ap = false;

	*naps = 0;
	memset(cur, 0, sizeof(cur));
	for (char *line = strtok_r(buf, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		char *p = strstr(line, "Interface ");
		if (p) {
			if (have && is_ap && cur[0]) {
				if (*naps < MAX_APS) {
					memcpy(aps[*naps], cur, sizeof(aps[*naps]));
					(*naps)++;
				} else if (!warn_ap_cap) {
					warn_ap_cap = true;
				}
			}
			p += 10;
			char *e = p;
			while (*e && *e != ' ' && *e != '\t' && *e != '\r') e++;
			have = false;
			is_ap = false;
			cur[0] = 0;
			if (e - p > 0 && e - p < IFNAMSIZ) {
				/* allowed netdev name chars only: the name is
				 * later embedded in argv[] commands. */
				bool ok = true;
				for (char *q = p; q < e; q++)
					if (!((*q >= 'a' && *q <= 'z') ||
					      (*q >= 'A' && *q <= 'Z') ||
					      (*q >= '0' && *q <= '9') ||
					      *q == '_' || *q == '-' || *q == '.'))
						ok = false;
				memcpy(cur, p, e - p);
				cur[e - p] = 0;
				have = ok;
			}
			continue;
		}
		if (have && strstr(line, "type "))
			is_ap = strstr(line, " AP") != NULL;
	}
	if (have && is_ap && cur[0]) {
		if (*naps < MAX_APS) {
			memcpy(aps[*naps], cur, sizeof(aps[*naps]));
			(*naps)++;
		} else if (!warn_ap_cap) {
			warn_ap_cap = true;
		}
	}
}

/* Refresh the AP list and station tables.  Key robustness rules:
 *  - iw dev failing/empty, or returning no AP at all while we had APs, keeps
 *    the previous tables (wifi reload windows must not wipe every rule).
 *  - A previously known AP that is absent from a scan gets a grace period
 *    (AP_GRACE_REFRESHES * 10 s): its stations and rules are kept across a
 *    reload, and dropped only if the AP stays gone.
 *  - A station dump that fails/truncates keeps that AP's previous stations.
 *  - Stations are deduplicated by MAC (strongest signal wins). */
static void refresh_sta(int t)
{
	char *buf = NULL, *sbuf = NULL;
	size_t blen = 0, slen = 0;
	bool trunc = false;
	char new_aps[MAX_APS][IFNAMSIZ];
	int new_naps = 0;
	char merged[MAX_APS][IFNAMSIZ];
	int merged_miss[MAX_APS];
	char carry_ap[MAX_APS][IFNAMSIZ];
	int ncarry = 0;
	int merged_n = 0;
	struct sta newsta[MAX_STA];
	int nnew = 0;

	sta_ts = t;
	{
		char *a[] = { "dev", NULL };
		if (run_iw_out(a, &buf, &blen, &trunc) != 0 || !buf || trunc || !blen) {
			free(buf);
			return;		/* iw hiccup / empty output: keep previous tables */
		}
	}
	build_aps(buf, new_aps, &new_naps);
	free(buf);
	if (warn_ap_cap) {
		warn_ap_cap = false;
		logmsg("warning: more than %d AP interfaces; extra APs ignored", MAX_APS);
	}
	if (new_naps == 0 && n_aps > 0)
		return;			/* transient no-AP window: keep old tables */

	/* Merge: fresh APs first (miss=0), then old APs still within grace. */
	for (int j = 0; j < new_naps && merged_n < MAX_APS; j++) {
		memcpy(merged[merged_n], new_aps[j], IFNAMSIZ);
		merged_miss[merged_n] = 0;
		merged_n++;
	}
	for (int i = 0; i < n_aps && merged_n < MAX_APS; i++) {
		bool seen = false;
		for (int j = 0; j < new_naps; j++)
			if (!strcmp(new_aps[j], ap_list[i])) { seen = true; break; }
		if (seen || ap_miss[i] >= AP_GRACE_REFRESHES)
			continue;
		memcpy(merged[merged_n], ap_list[i], IFNAMSIZ);
		merged_miss[merged_n] = ap_miss[i] + 1;
		merged_n++;
	}
	memcpy(ap_list, merged, sizeof(merged[0]) * merged_n);
	memcpy(ap_miss, merged_miss, sizeof(merged_miss[0]) * merged_n);
	n_aps = merged_n;

	for (int j = 0; j < n_aps; j++) {
		bool fresh = false;
		for (int k = 0; k < new_naps; k++)
			if (!strcmp(new_aps[k], ap_list[j])) { fresh = true; break; }
		if (!fresh) {
			/* AP absent this scan (grace): defer carry to second pass so
			 * all fresh APs are loaded first regardless of iw dev order. */
			if (ncarry < MAX_APS) {
				memcpy(carry_ap[ncarry], ap_list[j], IFNAMSIZ);
				carry_ap[ncarry][IFNAMSIZ - 1] = 0;
				ncarry++;
			}
			continue;
		}
		sbuf = NULL;
		slen = 0;
		trunc = false;
		{
			char *a[] = { "dev", ap_list[j], "station", "dump", NULL };
			int rc = run_iw_out(a, &sbuf, &slen, &trunc);
			if (rc != 0 || !sbuf || trunc) {
				/* dump failed/truncated: defer carry to second pass */
				free(sbuf);
				if (ncarry < MAX_APS) {
					memcpy(carry_ap[ncarry], ap_list[j], IFNAMSIZ);
					carry_ap[ncarry][IFNAMSIZ - 1] = 0;
					ncarry++;
				}
				continue;
			}
		}
		{
			char *save2 = NULL;
			unsigned m[6];
			bool have = false;
			struct sta cur;

			memset(&cur, 0, sizeof(cur));
			for (char *line = strtok_r(sbuf, "\n", &save2); line; line = strtok_r(NULL, "\n", &save2)) {
				if (!strncmp(line, "Station ", 8)) {
					if (have)
						add_newsta(newsta, &nnew, &cur, false);
					have = false;
					if (sscanf(line + 8, "%x:%x:%x:%x:%x:%x", &m[0], &m[1], &m[2], &m[3], &m[4], &m[5]) != 6)
						continue;
					memset(&cur, 0, sizeof(cur));
					for (int k = 0; k < 6; k++) cur.mac[k] = (uint8_t)m[k];
					memcpy(cur.ap, ap_list[j], sizeof(cur.ap));
					cur.ap[sizeof(cur.ap) - 1] = 0;
					cur.sig = -1000;
					have = true;
					continue;
				}
				if (!have) continue;
				{
					char *sp = strstr(line, "signal:");
					if (sp) {
						int sv = atoi(sp + 7);
						if (sv < -100 || sv > 0) sv = -1000;
						cur.sig = sv;
					}
				}
			}
			if (have)
				add_newsta(newsta, &nnew, &cur, false);
		}
		free(sbuf);
	}
	/* Second pass: merge stations from grace / dump-failed APs ONLY for MACs
	 * not already reported by any fresh AP (from_grace=true), so result is
	 * independent of iw dev ordering (fixes stale-AP-first overwrite). */
	for (int c = 0; c < ncarry; c++) {
		for (int k = 0; k < nsta; k++)
			if (!strcmp(sta[k].ap, carry_ap[c]))
				add_newsta(newsta, &nnew, &sta[k], true);
	}
	memcpy(sta, newsta, sizeof(struct sta) * nnew);
	nsta = nnew;
}

static const char *sta_ap(const uint8_t *mac)
{
	for (int i = 0; i < nsta; i++)
		if (!memcmp(sta[i].mac, mac, 6))
			return sta[i].ap;
	return NULL;
}

static void mac_str(const uint8_t *m, char *out)
{
	sprintf(out, "%02x:%02x:%02x:%02x:%02x:%02x", m[0], m[1], m[2], m[3], m[4], m[5]);
}

static void ip_str(uint32_t ip, char *out)
{
	struct in_addr a = { .s_addr = ip };
	inet_ntop(AF_INET, &a, out, 32);
}

static void flow_ips(const struct flow *f, char *sip, char *dip)
{
	if (f->af == 6) {
		struct in6_addr s, d;
		memcpy(&s, f->s6, 16);
		memcpy(&d, f->d6, 16);
		inet_ntop(AF_INET6, &s, sip, 48);
		inet_ntop(AF_INET6, &d, dip, 48);
	} else {
		ip_str(f->sip, sip);
		ip_str(f->dip, dip);
	}
}

/* Log-friendly form: IPv6 addresses in brackets so "addr:port" is unambiguous. */
static void flow_ips_disp(const struct flow *f, char *sip, size_t slen,
			  char *dip, size_t dlen)
{
	char a[48], b[48];
	flow_ips(f, a, b);
	if (f->af == 6) {
		snprintf(sip, slen, "[%s]", a);
		snprintf(dip, dlen, "[%s]", b);
	} else {
		snprintf(sip, slen, "%s", a);
		snprintf(dip, dlen, "%s", b);
	}
}

/* ---------------- rules ---------------- */
static void delete_rule(struct flow *f, int t, const char *why);
static int ensure_clsact(void);
static int sta_index_by_mac(const uint8_t *mac);
static int install_rule(struct flow *f, int t);

static int install_rule(struct flow *f, int t)
{
	char sip[48], dip[48], smac[20], dmac[20];
	int pref = alloc_pref(t);
	if (pref < 0) {
		f->next_try = t + 5;
		n_full++;
		return -1;
	}
	/* Always redirect to the STA's CURRENT AP (never a stale f->ap left over
	 * from a previously failed roam delete). */
	const char *cur_ap = sta_ap(f->dmac);
	if (cur_ap)
		snprintf(f->ap, sizeof(f->ap), "%s", cur_ap);
	mac_str(f->smac, smac);
	mac_str(f->dmac, dmac);
	flow_ips(f, sip, dip);
	char disp_s[64], disp_d[64];
	flow_ips_disp(f, disp_s, sizeof(disp_s), disp_d, sizeof(disp_d));
	char sport[8], dport[8], prefs[16], hstr[16];
	snprintf(sport, sizeof(sport), "%u", f->sport);
	snprintf(dport, sizeof(dport), "%u", f->dport);
	snprintf(prefs, sizeof(prefs), "%d", pref);
	snprintf(hstr, sizeof(hstr), "0x%x", handle_for_pref(pref));
	char *args[] = { "filter", "add", "dev", IFACE, "ingress", "protocol",
			 f->af == 6 ? "ipv6" : "ip",
			 "pref", prefs, "handle", hstr, "flower",
			 "indev", IFACE, "skip_sw",
			 "src_mac", smac, "dst_mac", dmac,
			 "ip_proto", f->proto == 17 ? "udp" : "tcp",
			 "src_ip", sip, "dst_ip", dip,
			 "src_port", sport, "dst_port", dport,
			 "action", "mirred", "egress", "redirect", "dev", f->ap };
	char err[256];
	bool qdisc_missing = false;
	int rc = run_tc((int)(sizeof(args) / sizeof(args[0])), args, err, sizeof(err));
	if (rc != 0) {
		if (strstr(err, "Parent Qdisc") || strstr(err, "No such file"))
			qdisc_missing = true;
		if (strstr(err, "Parent Qdisc") || strstr(err, "Invalid argument") ||
		    strstr(err, "No such file")) {
			if (ensure_clsact() == 0)
				qdisc_missing = true;	/* qdisc genuinely missing (re-create failed) */
		}
		/* Clear ONLY our own handle at this pref on failure-retry (never
		 * touch another owner's handle at the same pref). */
		{
			char *del[] = { "filter", "del", "dev", IFACE, "ingress",
					"protocol", f->af == 6 ? "ipv6" : "ip",
					"pref", prefs, "handle", hstr, "flower" };
			run_tc((int)(sizeof(del) / sizeof(del[0])), del, NULL, 0);
		}
		rc = run_tc((int)(sizeof(args) / sizeof(args[0])), args, err, sizeof(err));
	}
	if (rc != 0) {
		/* Foreign / legacy / conflicting rule at this pref: skip THIS pref for
		 * RETRY_AFTER seconds and retry the flow on another free pref quickly
		 * (do not count as flow failure backoff for pref conflicts). */
		/* Target tc uses libnl-tiny with an extack no-op stub: kernel returns
		 * -EINVAL for protocol/kind mismatch, so tc prints only
		 * "RTNETLINK answers: Invalid argument" (or "File exists"). */
		bool pref_conflict = (strstr(err, "File exists") ||
				      strstr(err, "mismatch") || strstr(err, "Mismatch") ||
				      strstr(err, "does not match") ||
				      (strstr(err, "Invalid argument") && !qdisc_missing));
		if (pref_conflict) {
			pref_bad_until[pref - PREF_FIRST] = t + RETRY_AFTER;
			pref_conf_streak++;
			/* cap extreme all-occupied probing: after a full pass of conflicts
			 * back off this flow's conflict retry to 10s instead of 1s. */
			f->next_try = t + (pref_conf_streak >= PREF_COUNT ? 10 : 1);
			n_fail++;
			logmsg("pref %d conflict (external/legacy rule?), skip 20s and retry flow in %ds: %.120s", pref, pref_conf_streak >= PREF_COUNT ? 10 : 1, err);
			return -1;
		}
		f->tries++;
		n_fail++;
		if (f->tries >= MAX_TRIES) {
			f->tries = 0;
			f->next_try = t + FULL_RETRY_AFTER;
			logmsg("add backoff pref=%d after %d failures: retry in %ds: %.120s",
			       pref, MAX_TRIES, FULL_RETRY_AFTER, err);
		} else {
			f->next_try = t + RETRY_AFTER;
		}
		logmsg("add pref=%d failed rc=%d: %.160s", pref, rc, err);
		return -1;
	}
	f->pref = pref;
	f->installed = true;
	pref_conf_streak = 0;
	f->low_since = 0; f->low_prev = 0;
	f->kb_ts = 0; f->kb_ok = 0;
	f->delfail = false;
	if (f->was_guard) {
		/* Reinstalling from a guard cool-down / unlock: stay on hardware
		 * for GUARD_REARM_SECS without re-ejection, and if throughput is
		 * still low afterwards let the guard eject again by seeding peak. */
		f->guard_rearm_until = t + GUARD_REARM_SECS;
		f->rate_peak = GUARD_PEAK_MBPS;
		f->was_guard = false;
		f->no_offload_until = 0;
		int si = sta_index_by_mac(f->dmac);
		if (si >= 0) { sta[si].rx_ts = 0; sta[si].rx_bytes = 0; }
	} else {
		f->rate_peak = 0;
	}
	/* TTL jitter over a wider 0..7s spread than a 4s band reduces bursts. */
	f->exp = t + RULE_TTL + (int)((f - flows) % 7);
	f->tries = 0;
	pref_owner[pref - PREF_FIRST] = (int)(f - flows) + 1;
	n_add++;
	{
		char sp[16], dp[16];
		snprintf(sp, sizeof(sp), "%u", f->sport);
		snprintf(dp, sizeof(dp), "%u", f->dport);
		logmsg("add pref=%d %s %s %s:%s -> %s:%s via %s after %lluB/%upkt on cpu", pref,
		       f->af == 6 ? "v6" : "v4", f->proto == 17 ? "udp" : "tcp", disp_s, sp, disp_d, dp,
		       f->ap, (unsigned long long)f->bytes, f->pkts);
	}
	return 0;
}

static void delete_rule(struct flow *f, int t, const char *why)
{
	if (!f->installed) return;
	char prefs[16], hstr[16];
	snprintf(prefs, sizeof(prefs), "%d", f->pref);
	snprintf(hstr, sizeof(hstr), "0x%x", handle_for_pref(f->pref));
	char *args[] = { "filter", "del", "dev", IFACE, "ingress",
			 "protocol", f->af == 6 ? "ipv6" : "ip",
			 "pref", prefs, "handle", hstr, "flower" };
	char err[256];
	int rc = run_tc((int)(sizeof(args) / sizeof(args[0])), args, err, sizeof(err));
	if (rc != 0 && !strstr(err, "No such file") &&
	    !strstr(err, "Invalid argument") && !strstr(err, "Cannot find") &&
	    !strstr(err, "Parent Qdisc")) {
		if (!f->delfail) {
			char sip[64], dip[64], sp[16], dp[16];
			flow_ips_disp(f, sip, sizeof(sip), dip, sizeof(dip));
			snprintf(sp, sizeof(sp), "%u", f->sport);
			snprintf(dp, sizeof(dp), "%u", f->dport);
			logmsg("del pref=%d failed rc=%d: %.120s (%s:%s -> %s:%s)", f->pref, rc, err, sip, sp, dip, dp);
		}
		f->delfail = true;
		f->exp = t + 2;
		return;
	}
	f->delfail = false;
	f->installed = false;
	if (f->pref >= PREF_FIRST && f->pref <= PREF_LAST)
		pref_owner[f->pref - PREF_FIRST] = 0;
	n_del++;
	{
		char sip[64], dip[64], sp[16], dp[16];
		flow_ips_disp(f, sip, sizeof(sip), dip, sizeof(dip));
		snprintf(sp, sizeof(sp), "%u", f->sport);
		snprintf(dp, sizeof(dp), "%u", f->dport);
		logmsg("del pref=%d (%s) %s:%s -> %s:%s", f->pref, why, sip, sp, dip, dp);
	}
	f->pref = -1;
}

/* ---------------- frame handling ---------------- */
/* Find the L4 header offset in an IPv6 packet.  Only unfragmented packets
 * are supported: any Fragment header (nh==44) is rejected, matching Linux
 * tc-flower which never fills the ports key for fragmented IPv6 packets
 * (flow_dissector.c sets FLOW_DIS_IS_FRAGMENT whenever nh==44).  At most 5
 * extension headers (hop-by-hop/routing/destination-options) are skipped.
 */
static int ipv6_l4_offset(const uint8_t *b, int n, int l3, uint8_t *proto_out)
{
	if (n < l3 + 40) return 0;
	uint8_t nh = b[l3 + 6];
	int off = l3 + 40;
	for (int i = 0; i < 6; i++) {
		if (nh == 6 || nh == 17) { *proto_out = nh; return off; }
		if (nh == 0 || nh == 43 || nh == 60) {
			if (n < off + 2) return 0;
			uint8_t next = b[off];
			int step = (b[off + 1] + 1) * 8;
			off += step;
			nh = next;
		} else {
			/* 44 (fragment), 58 (ICMPv6), 59 (no next header), AH,
			 * ESP, ...: not a 5-tuple flow we can offload. */
			return 0;
		}
		if (off > l3 + 40 + 128 || n < off) return 0;
	}
	return 0;
}

/* Pick a flow-table slot to reuse when the table is full: prefer the oldest
 * uninstalled non-bulk candidate, then the oldest uninstalled flow. */
static int flow_evict_one(void)
{
	int best = -1;
	for (int pass = 0; pass < 2; pass++) {
		for (int i = 0; i < MAX_FLOWS; i++) {
			struct flow *f = &flows[i];
			if (!f->used || f->installed) continue;
			if (pass == 0 && f->bytes >= THRESHOLD) continue;
			if (best < 0 || f->last < flows[best].last) best = i;
		}
		if (best >= 0) break;
	}
	if (best < 0) return -1;
	flow_release(best);
	n_evict++;
	return best;
}

static int handle_frame(const uint8_t *b, int n, int t)
{
	/* Ethernet minimum for IPv4 (14+20+8) / IPv6 (14+40+8) is checked after
	 * the ethertype; n >= 42 lets us read the IPv4 header safely. */
	if (n < 42) return 0;
	/* Cheap ethertype gate first: non-IPv4/IPv6 frames never matter. */
	if (!((b[12] == 0x08 && b[13] == 0x00) ||
	      (b[12] == 0x86 && b[13] == 0xdd)))
		return 0;
	const char *ap = sta_ap(b);                           /* dst mac → STA */
	if (!ap) return 0;

	struct flow k;
	memset(&k, 0, sizeof(k));
	k.af = 4;
	k.pref = -1; k.chain = -1;

	uint32_t iplen = 0;
	int l4 = 0;

	if (b[12] == 0x08 && b[13] == 0x00) {                 /* IPv4 */
		int ihl = b[14] & 15;
		if (ihl < 5) return 0;
		uint8_t proto = b[23];
		if (proto != 6 && proto != 17) return 0;
		if (((b[20] << 8) | b[21]) & 0x3fff) return 0;   /* MF/offset: no fragments */
		uint32_t tot = (uint32_t)((b[16] << 8) | b[17]);
		l4 = 14 + ihl * 4;
		/* The declared IP length must contain the L4 ports and must not
		 * exceed the captured frame (Ethernet padding is not IP payload;
		 * forged tot_len must not inflate the byte counter). */
		if (tot < (uint32_t)ihl * 4 + 8) return 0;
		if (tot > (uint32_t)(n - 14)) return 0;
		if (l4 + 8 > 14 + (int)tot) return 0;   /* 8-byte min L4 header */
		iplen = tot;
		memcpy(k.smac, b + 6, 6);
		memcpy(k.dmac, b, 6);
		memcpy(&k.sip, b + 26, 4);
		memcpy(&k.dip, b + 30, 4);
		k.sport = (uint16_t)((b[l4] << 8) | b[l4 + 1]);
		k.dport = (uint16_t)((b[l4 + 2] << 8) | b[l4 + 3]);
		k.proto = proto;
	} else if (b[12] == 0x86 && b[13] == 0xdd) {           /* IPv6 */
		uint8_t proto = 0;
		if (!ipv6_enabled) return 0;
		if (n < 14 + 40 + 8) return 0;
		uint32_t plen = (uint32_t)((b[18] << 8) | b[19]);
		if (plen == 0) return 0;               /* jumbogram: leave on CPU */
		uint32_t tot = plen + 40;
		if (tot > (uint32_t)(n - 14)) return 0;
		/* Bound extension-header walking by the declared IPv6 packet
		 * length (Ethernet padding must never be parsed as an ext hdr). */
		l4 = ipv6_l4_offset(b, 14 + (int)tot, 14, &proto);
		if (!l4) return 0;
		/* 8-byte minimum L4 header (UDP; TCP is 20) like the IPv4 check */
		if ((uint32_t)l4 + 8 > 14 + tot) return 0;
		iplen = tot;
		memcpy(k.smac, b + 6, 6);
		memcpy(k.dmac, b, 6);
		memcpy(k.s6, b + 22, 16);
		memcpy(k.d6, b + 38, 16);
		k.sport = (uint16_t)((b[l4] << 8) | b[l4 + 1]);
		k.dport = (uint16_t)((b[l4 + 2] << 8) | b[l4 + 3]);
		k.proto = proto;
		k.af = 6;
	} else {
		return 0;
	}

	int idx = flow_find(&k);
	if (idx >= 0) {
		struct flow *f = &flows[idx];
		f->bytes += iplen;
		f->pkts++;
		f->last = t;
		if (strcmp(f->ap, ap)) {
			if (f->installed) {
				/* Throttle retries: never fork tc on every frame
				 * (AF_PACKET taps run before ingress tc). */
				if (!f->delfail || t >= f->exp)
					delete_rule(f, t, "roamed");
				if (f->installed)
					return 1;
			}
			snprintf(f->ap, sizeof(f->ap), "%s", ap);
		}
		return 1;
	}
	if (flow_count >= MAX_FLOWS) {
		/* anti table-fill: evict the oldest uninstalled flow instead of
		 * dropping the new flow (micro-flow churn cannot starve learning) */
		if (flow_evict_one() < 0) {
			n_full++;
			return 0;
		}
	}
	idx = flow_alloc();
	if (idx < 0) return 0;
	struct flow *f = &flows[idx];
	memset(f, 0, sizeof(*f));
	memcpy(f->smac, k.smac, 6);
	memcpy(f->dmac, k.dmac, 6);
	f->af = k.af;
	f->sip = k.sip; f->dip = k.dip;
	memcpy(f->s6, k.s6, 16);
	memcpy(f->d6, k.d6, 16);
	f->sport = k.sport; f->dport = k.dport;
	f->proto = k.proto;
	f->used = true;
	f->installed = false;
	f->delfail = false;
	f->pref = -1;
	f->chain = -1;
	f->exp = 0; f->tries = 0; f->next_try = 0;
	f->rate_peak = 0; f->low_since = 0; f->low_prev = 0; f->no_offload_until = 0;
	snprintf(f->ap, sizeof(f->ap), "%s", ap);
	f->bytes = iplen;
	f->pkts = 1;
	f->first = t;
	f->last = t;
	flow_link(idx);
	flow_count++;
	return 1;
}

/* ---------------- gate & tick ---------------- */
static int sta_index_by_mac(const uint8_t *mac)
{
	for (int i = 0; i < nsta; i++)
		if (!memcmp(sta[i].mac, mac, 6))
			return i;
	return -1;
}

static void offload_pass(int t)
{
	static int bulk_tcp[MAX_STA], bulk_udp[MAX_STA];
	memset(bulk_tcp, 0, sizeof(int) * nsta);
	memset(bulk_udp, 0, sizeof(int) * nsta);
	/* per-STA bulk counters (for uninstalled candidates); active = CPU frames
	 * within ACTIVE_WINDOW.  Installed TCP rules stay until TTL (then refresh
	 * through one CPU cycle) or collapse/station-gone removal.
	 * UDP: installed flows keep counting until their rule expires. */
	for (int i = 0; i < MAX_FLOWS; i++) {
		struct flow *f = &flows[i];
		if (!f->used || f->bytes < THRESHOLD) continue;
		int active = (t - f->last) <= ACTIVE_WINDOW;
		if (!active) continue;
		int si = sta_index_by_mac(f->dmac);
		if (si < 0) continue;
		if (f->proto == 17) bulk_udp[si]++; else bulk_tcp[si]++;
	}
	for (int i = 0; i < MAX_FLOWS; i++) {
		struct flow *f = &flows[i];
		if (!f->used || f->bytes < THRESHOLD) continue;
		int si = sta_index_by_mac(f->dmac);
		if (si < 0) continue;
		int nt = bulk_tcp[si], nu = bulk_udp[si];
		if (f->installed) {
			/* An installed rule only leaves on TTL refresh (tick GC),
			 * station loss or collapse guard -- never just because its
			 * packets bypass CPU (installed flows produce no meaningful CPU learning
	 * traffic; AF_PACKET taps can still see them). */
		} else {
			int n = f->proto == 17 ? nu : nt;
			int need = f->proto == 17 ? min_udp : min_tcp;
			int active = (t - f->last) <= ACTIVE_WINDOW;
			/* need == 0 disables automatic offload for that protocol. */
			if (need > 0 && n >= need && active && t >= f->next_try &&
			    t >= f->no_offload_until)
				install_rule(f, t);
		}
	}
}

/* Single-flow collapse guard (anti-flap): for stations that have exactly one
 * installed TCP flow, compare the station's downlink throughput (iw station
 * dump tx bytes, sampled every second) against that flow's peak.  Only a
 * *sustained* low rate (>= guard_secs consecutive seconds below guard_mbps
 * after reaching GUARD_PEAK_MBPS) triggers fallback to the CPU path (delete
 * rule + cooldown for that 5-tuple).
 *
 * Efficiency: precompute per-STA installed TCP counts once (O(MAX_FLOWS)),
 * only run iw on APs that actually have a guarded STA (or when diag is on),
 * and execute iw directly via execv (no /bin/sh). */
static void rate_check(int t)
{
	int tcp_cnt[MAX_STA], tcp_idx[MAX_STA];
	bool need = false;

	if (!single_guard && !diag)
		return;			/* nothing to do: no guard, no diag */
	for (int i = 0; i < MAX_STA; i++) {
		tcp_cnt[i] = 0;
		tcp_idx[i] = -1;
	}
	for (int i = 0; i < MAX_FLOWS; i++) {
		struct flow *f = &flows[i];
		int si;

		if (!f->used || !f->installed || f->proto != 6)
			continue;
		si = sta_index_by_mac(f->dmac);
		if (si < 0)
			continue;
		if (tcp_cnt[si] == 0)
			tcp_idx[si] = i;
		if (tcp_cnt[si] < 2)
			tcp_cnt[si]++;
	}
	if (single_guard) {
		for (int si = 0; si < nsta; si++)
			if (tcp_cnt[si] == 1) { need = true; break; }
	}
	if (!need && !diag)
		return;

	for (int a = 0; a < n_aps; a++) {
		bool ap_need = diag ? true : false;
		char dline[600];
		int dn = 0;
		char *sbuf = NULL;
		size_t slen = 0;
		bool tr = false;
		char *aargs[] = { "dev", ap_list[a], "station", "dump", NULL };

		if (!ap_need && single_guard) {
			for (int si = 0; si < nsta; si++)
				if (tcp_cnt[si] == 1 && !strcmp(sta[si].ap, ap_list[a])) {
					ap_need = true;
					break;
				}
		}
		if (!ap_need)
			continue;
		if (run_iw_out(aargs, &sbuf, &slen, &tr) != 0 || !sbuf || tr) {
			free(sbuf);
			/* dump failed/truncated: break consecutive low samples so an
			 * unmeasured gap can never count towards guard_secs. */
			for (int si = 0; si < nsta; si++)
				if (tcp_cnt[si] == 1 && tcp_idx[si] >= 0 &&
				    !strcmp(sta[si].ap, ap_list[a])) {
					struct flow *f = &flows[tcp_idx[si]];
					f->low_since = 0;
					f->low_prev = 0;
				}
			continue;
		}

		{
			char *save2 = NULL;
			uint8_t cmac[6];
			unsigned m[6];
			bool have = false;
			int cur_sig = -1000;

			memset(cmac, 0, sizeof(cmac));
			for (char *line = strtok_r(sbuf, "\n", &save2); line; line = strtok_r(NULL, "\n", &save2)) {
				if (!strncmp(line, "Station ", 8)) {
					have = sscanf(line + 8, "%x:%x:%x:%x:%x:%x",
						      &m[0], &m[1], &m[2], &m[3], &m[4], &m[5]) == 6;
					if (have) {
						for (int k = 0; k < 6; k++)
							cmac[k] = (uint8_t)m[k];
						cur_sig = -1000;
					}
					continue;
				}
				if (!have)
					continue;
				{
					char *sp = strstr(line, "signal:");
					if (sp) {
						int sv = atoi(sp + 7);
						if (sv < -100 || sv > 0) sv = -1000;
						cur_sig = sv;
						continue;
					}
				}
				{
					char *p = strstr(line, "tx bytes:");
					if (!p)
						continue;
					{
						unsigned long long rx = strtoull(p + 9, NULL, 10);
						int si = -1;
						/* dedupe MAC on this AP: pick the strongest sample */
						for (int k = 0; k < nsta; k++) {
							if (memcmp(sta[k].mac, cmac, 6))
								continue;
							if (strcmp(sta[k].ap, ap_list[a]))
								continue;
							if (si < 0 || cur_sig > sta[k].sig) si = k;
						}
						if (si < 0)
							continue;
						{
							int dt = t - sta[si].rx_ts;
							int mbps = -1;
							if (sta[si].rx_ts && dt > 0) {
								if (rx >= sta[si].rx_bytes)
									mbps = (int)(((rx - sta[si].rx_bytes) * 8) /
										     ((unsigned long long)dt * 1000000ULL));
							}
							sta[si].rx_bytes = rx;
							sta[si].rx_ts = t;
							if (diag && mbps >= 0 && dn < (int)sizeof(dline) - 48)
								dn += snprintf(dline + dn, sizeof(dline) - dn,
									       " %02x:%02x:%02x:%02x:%02x:%02x=%d",
									       cmac[0], cmac[1], cmac[2], cmac[3],
									       cmac[4], cmac[5], mbps);
							if (mbps < 0) {
								for (int j = 0; j < MAX_FLOWS; j++) {
									struct flow *f = &flows[j];
									if (f->used && f->installed && f->proto == 6 &&
									    !memcmp(f->dmac, cmac, 6)) {
										f->low_since = 0;
										f->low_prev = 0;
									}
								}
							} else if (single_guard && tcp_cnt[si] == 1 && tcp_idx[si] >= 0) {
								struct flow *f = &flows[tcp_idx[si]];
								if (mbps > f->rate_peak)
									f->rate_peak = mbps;
								if (mbps < guard_mbps) {
									/* Require low samples <=2s apart: a gap from failed
									 * iw / missing STA restarts the low window. */
									if (!f->low_since || t - f->low_prev > 2)
										f->low_since = t;
									f->low_prev = t;
								} else {
									f->low_since = 0;
									f->low_prev = 0;
								}
								if (f->rate_peak >= GUARD_PEAK_MBPS &&
								    f->low_since &&
								    t >= f->guard_rearm_until &&
								    (t - f->low_since) >= guard_secs) {
									char sip[64], dip[64];
									flow_ips_disp(f, sip, sizeof(sip), dip, sizeof(dip));
									logmsg("rate-low: %s->%s ap=%s rate %d Mbps (< %d Mbps for %d s, peak %d) -> del rule / fallback to CPU",
									       sip, dip, f->ap, mbps, guard_mbps,
									       t - f->low_since, f->rate_peak);
									delete_rule(f, t, "rate-low guard");
									f->no_offload_until = t + guard_cooldown;
									f->was_guard = true;
									f->rate_peak = 0;
									f->low_since = 0;
									f->low_prev = 0;
								}
							}
						}
					}
				}
			}
		}
		free(sbuf);
		if (diag && dn > 0)
			logmsg("diag: ap=%s%s", ap_list[a], dline);
	}
}

/* Returns 1 = present, 0 = confirmed absent (command ok, no clsact),
 * -1 = unknown (command failed / timed out / output truncated). */
static int clsact_present(void)
{
	char *out = NULL, *save = NULL;
	size_t len = 0;
	bool tr = false;
	int has = 0;
	char *a[] = { "qdisc", "show", "dev", IFACE, NULL };

	if (run_tc_out(a, &out, &len, &tr) != 0 || !out || tr) {
		free(out);
		return -1;
	}
	for (char *line = strtok_r(out, "\n", &save); line; line = strtok_r(NULL, "\n", &save))
		if (strstr(line, "clsact")) { has = 1; break; }
	free(out);
	return has;
}

/* Returns 1 = present (or successfully created), 0 = confirmed missing and
 * recreate failed, -1 = unknown (qdisc show failed/truncated; caller must NOT
 * wipe state). */
static int ensure_clsact(void)
{
	char *args[] = { "qdisc", "add", "dev", IFACE, "clsact" };
	int p = clsact_present();
	char err[200];

	if (p == 1)
		return 1;
	if (p < 0)
		return -1;
	int rc = run_tc((int)(sizeof(args) / sizeof(args[0])), args, err, sizeof(err));
	if (rc == 0) {
		clsact_owned = 1;
		logmsg("reconcile: recreated missing clsact on %s", IFACE);
		return 1;
	}
	if (strstr(err, "File exists"))
		return 1;
	return 0;
}
/* Cross-check the kernel's tc filters in our pref range against pref_owner
 * (self-healing): stray filters are removed, and installed flows whose
 * filter vanished are marked un-installed so they re-install on the next
 * CPU frame.  Runs every 60s. */
static void reconcile(int t)
{
	bool trunc = false;
	char *out = NULL, *save = NULL;
	size_t olen = 0;
	unsigned char our_seen[PREF_COUNT], our_proto[PREF_COUNT];

	int ec = ensure_clsact();
	if (ec < 0) {
		/* qdisc show failed/unknown: do not assume clsact is missing. */
		return;
	}
	if (ec == 0) {
		bool any = false;

		for (int i = 0; i < MAX_FLOWS; i++) {
			struct flow *f = &flows[i];
			if (f->used && f->installed) {
				f->installed = false;
				f->pref = -1;
				f->next_try = 0;
				f->delfail = false;
				f->exp = 0;
				any = true;
			}
		}
		if (any) {
			for (int p = 0; p < PREF_COUNT; p++)
				pref_owner[p] = 0;
			logmsg("reconcile: clsact missing and recreate failed; marked installed flows for re-install");
		}
		return;
	}

	{
		char *a[] = { "filter", "show", "dev", IFACE, "ingress", NULL };
		if (run_tc_out(a, &out, &olen, &trunc) != 0 || !out) {
			free(out);
			return;
		}
	}
	if (trunc) {
		free(out);
		logmsg("reconcile: skipped (tc output truncated)");
		return;
	}
	memset(our_seen, 0, sizeof(our_seen));
	memset(our_proto, 0, sizeof(our_proto));
	for (char *line = strtok_r(out, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		char *p = strstr(line, " pref ");
		char *hp = strstr(line, " handle ");
		int n;
		unsigned long h = 0;
		unsigned char bit;

		/* Only count per-filter handle blocks (the summary "filter ... chain 0"
		 * header without 'handle' also contains 'pref'). */
		if (!p || !hp)
			continue;
		n = atoi(p + 6);
		if (n < PREF_FIRST || n > PREF_LAST)
			continue;
		if (sscanf(hp + 8, "0x%lx", &h) != 1)
			continue;
		if (h != handle_for_pref(n))
			continue;	/* foreign handle: never touch it */
		if (strstr(line, "protocol ipv6"))
			bit = 2;
		else if (strstr(line, "protocol ip"))
			bit = 1;
		else
			bit = 4;
		our_seen[n - PREF_FIRST] = 1;
		our_proto[n - PREF_FIRST] |= bit;
	}
	free(out);
	for (int p = 0; p < PREF_COUNT; p++) {
		int pref = PREF_FIRST + p;
		int own = pref_owner[p];

		if (our_seen[p] && !own) {
			/* An orphan handle of OURS without an owning flow: remove
			 * precisely by protocol+pref+handle+flower. */
			unsigned char bits = our_proto[p];
			char prefs[16], hstr[16];
			snprintf(prefs, sizeof(prefs), "%d", pref);
			snprintf(hstr, sizeof(hstr), "0x%x", handle_for_pref(pref));
			const char *protos[2];
			int np = 0;
			if (bits & 1) protos[np++] = "ip";
			if (bits & 2) protos[np++] = "ipv6";
			if (np == 0) protos[np++] = NULL;
			for (int k = 0; k < np; k++) {
				char *args[13];
				int ai = 0;
				args[ai++] = "filter"; args[ai++] = "del"; args[ai++] = "dev"; args[ai++] = IFACE;
				args[ai++] = "ingress";
				if (protos[k]) { args[ai++] = "protocol"; args[ai++] = (char *)protos[k]; }
				args[ai++] = "pref"; args[ai++] = prefs;
				args[ai++] = "handle"; args[ai++] = hstr; args[ai++] = "flower";
				args[ai] = NULL;
				if (run_tc(ai, args, NULL, 0) == 0)
					logmsg("reconcile: removed stray handle pref=%d", pref);
			}
		} else if (!our_seen[p] && own) {
			pref_owner[p] = 0;
			for (int i = 0; i < MAX_FLOWS; i++) {
				struct flow *f = &flows[i];
				if (f->used && f->installed && f->pref == pref) {
					f->installed = false;
					f->pref = -1;
					f->next_try = 0;
					f->delfail = false;
					f->exp = 0;
					logmsg("reconcile: pref=%d handle vanished (will re-install)", pref);
				}
			}
		} else if (our_seen[p] && own) {
			int i = own - 1;
			unsigned char want;

			if (i < 0 || i >= MAX_FLOWS || !flows[i].used ||
			    !flows[i].installed || flows[i].pref != pref) {
				pref_owner[p] = 0;
				continue;
			}
			want = flows[i].af == 6 ? 2 : 1;
			if (!(our_proto[p] & want)) {
				/* Another protocol owns this pref's block or protocol drifted. */
				pref_owner[p] = 0;
				flows[i].installed = false;
				flows[i].pref = -1;
				flows[i].next_try = t + 10;
				flows[i].delfail = false;
				flows[i].exp = 0;
				logmsg("reconcile: pref=%d protocol mismatch (want 0x%x, handle 0x%x); will retry", pref, want, our_proto[p]);
			}
		}
	}
}

/* Re-read the kernel IPv6 offload switch (x3_ipv6_offload) every ~10 s and
 * follow it: when it flips to 0, remove installed IPv6 rules so those flows
 * fall back to the CPU; when it flips back to 1, IPv6 learning resumes. */
static void refresh_ipv6_param(int t)
{
	static int i6_ts;
	int v;
	FILE *pf;

	if (t - i6_ts < 10)
		return;
	i6_ts = t;
	pf = fopen("/sys/module/airoha_eth/parameters/x3_ipv6_offload", "r");
	if (!pf)
		return;
	v = 1;
	if (fscanf(pf, "%d", &v) == 1)
		v = v ? 1 : 0;
	else
		v = ipv6_enabled;
	fclose(pf);
	if (v == ipv6_enabled)
		return;
	ipv6_enabled = v;
	logmsg("ipv6_enabled -> %d (kernel x3_ipv6_offload changed)", v);
	if (!v) {
		for (int i = 0; i < MAX_FLOWS; i++) {
			struct flow *f = &flows[i];
			if (f->used && f->installed && f->af == 6)
				delete_rule(f, t, "ipv6 offload disabled");
		}
	}
}

/* A flow ejected by the rate-low guard must not stay locked on the CPU for
 * the whole cool-down if it recovers: if its CPU byte rate climbs back above
 * UNLOCK_MBPS for UNLOCK_SECS consecutive seconds, lift the cool-down so the
 * next offload_pass can re-install the hardware rule. */
static void unlock_check(int t)
{
	for (int i = 0; i < MAX_FLOWS; i++) {
		struct flow *f = &flows[i];
		int dt, mbps;
		uint64_t db;

		if (!f->used || f->installed || f->no_offload_until <= t) {
			if (f->used && f->installed) {
				f->kb_ts = 0;
				f->kb_ok = 0;
			}
			continue;
		}
		if (!f->kb_ts) {
			f->kb_bytes = f->bytes;
			f->kb_ts = t;
			f->kb_ok = 0;
			continue;
		}
		dt = t - f->kb_ts;
		if (dt < 1)
			continue;
		db = f->bytes - f->kb_bytes;
		f->kb_bytes = f->bytes;
		f->kb_ts = t;
		mbps = (int)((db * 8) / ((uint64_t)dt * 1000000ULL));
		if (mbps >= UNLOCK_MBPS)
			f->kb_ok++;
		else
			f->kb_ok = 0;
		if (f->kb_ok >= UNLOCK_SECS) {
			char sip[64], dip[64];
			flow_ips_disp(f, sip, sizeof(sip), dip, sizeof(dip));
			logmsg("rate-low unlock: %s->%s CPU recovered %d Mbps for %d s -> re-install allowed",
			       sip, dip, mbps, f->kb_ok);
			f->no_offload_until = 0;
			f->next_try = t;
			f->kb_ts = 0;
			f->kb_ok = 0;
		}
	}
}

/* Log the AP list whenever it changes (a start-time snapshot otherwise makes
 * it look like a late 2.4G AP is never picked up). */
static void log_aps_if_changed(void)
{
	static char last[512];
	char cur[512] = "";

	for (int i = 0; i < n_aps; i++) {
		if (i)
			strncat(cur, ",", sizeof(cur) - strlen(cur) - 1);
		strncat(cur, ap_list[i], sizeof(cur) - strlen(cur) - 1);
	}
	if (strcmp(cur, last)) {
		snprintf(last, sizeof(last), "%s", cur);
		if (last[0] || cur[0])
			logmsg("aps: %s", cur[0] ? cur : "(none)");
	}
}

static void tick(int t)
{
	if (t - sta_ts >= STA_INTERVAL) {
		refresh_sta(t);
		log_aps_if_changed();
		refresh_ipv6_param(t);
		for (int i = 0; i < MAX_FLOWS; i++) {
			struct flow *f = &flows[i];
			if (!f->used) continue;
			const char *ap = sta_ap(f->dmac);
			if (!ap) {
				if (f->installed) {
					delete_rule(f, t, "station gone");
					if (f->installed) continue;   /* tc del failed: retry on next STA refresh */
				}
				flow_release(i);
			} else if (strcmp(ap, f->ap)) {
				if (f->installed) {
					delete_rule(f, t, "roamed");
					if (f->installed) continue;	/* retry on next STA refresh */
				}
				snprintf(f->ap, sizeof(f->ap), "%s", ap);
			}
		}
	}
	if (t - rec_ts >= 60) {
		rec_ts = t;
		reconcile(t);
	}
	if (t != rate_ts) {
		rate_ts = t;
		rate_check(t);
		unlock_check(t);
	}
	offload_pass(t);
	for (int i = 0; i < MAX_FLOWS; i++) {
		struct flow *f = &flows[i];
		if (!f->used) continue;
		if (f->installed) {
			if (t >= f->exp) delete_rule(f, t, "ttl");
		} else if (t - f->last > (f->bytes < THRESHOLD ? SHORT_GC : FLOW_GC)) {
			flow_release(i);
		}
	}
	if (t - log_ts >= LOG_INTERVAL) {
		log_ts = t;
		int inst = 0, inst_u = 0;
		unsigned long kdrop = 0;

		for (int i = 0; i < MAX_FLOWS; i++)
			if (flows[i].used && flows[i].installed) {
				inst++;
				if (flows[i].proto == 17) inst_u++;
			}
		{
			struct tpacket_stats st;
			socklen_t sl = sizeof(st);
			if (g_packet_fd >= 0 &&
			    getsockopt(g_packet_fd, SOL_PACKET, PACKET_STATISTICS,
				       &st, &sl) == 0)
				kdrop = st.tp_drops;
		}
		logmsg("state flows=%d rules=%d (udp=%d) add=%lu del=%lu fail=%lu full=%lu evict=%lu kdrop=%lu",
		       flow_count, inst, inst_u, n_add, n_del, n_fail, n_full, n_evict, kdrop);
	}
}


/* ---------------- setup / cleanup ---------------- */
/* Remove only handles belonging to this daemon (0x100..0x12f at pref 200..247),
 * each matched by its own protocol.  deadline_ms bounds total wall time. */
static void sweep_prefs(int64_t deadline_ms)
{
	char *out = NULL, *save = NULL;
	size_t olen = 0;
	bool tr = false;
	unsigned char present[PREF_COUNT];
	unsigned char pbits[PREF_COUNT];
	char *a[] = { "filter", "show", "dev", IFACE, "ingress", NULL };
	bool listed = false;

	memset(present, 0, sizeof(present));
	memset(pbits, 0, sizeof(pbits));
	if (run_tc_out(a, &out, &olen, &tr) == 0 && out && !tr) {
		listed = true;
		for (char *line = strtok_r(out, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
			char *pp = strstr(line, " pref ");
			char *hp = strstr(line, " handle ");
			int n;
			unsigned long h = 0;
			unsigned char b;

			if (!pp || !hp)
				continue;
			n = atoi(pp + 6);
			if (n < PREF_FIRST || n > PREF_LAST)
				continue;
			if (sscanf(hp + 8, "0x%lx", &h) != 1 || h != handle_for_pref(n))
				continue;
			b = strstr(line, "protocol ipv6") ? 2 : (strstr(line, "protocol ip") ? 1 : 0);
			present[n - PREF_FIRST] = 1;
			pbits[n - PREF_FIRST] |= b;
		}
	}
	free(out);

	if (!listed) {
		/* Listing unavailable: sweep all deterministic own handles (only
		 * handle 0x100..0x12f at pref 200..247, protocols ip & ipv6), strictly
		 * obeying deadline / 2nd signal; never touches foreign rules. */
		for (int p = 0; p < PREF_COUNT; p++) {
			if (now_ms() >= deadline_ms || sig_count >= 2)
				break;
			present[p] = 1;
			pbits[p] = 3;
		}
	}
	for (int p = 0; p < PREF_COUNT; p++) {
		if (!present[p])
			continue;
		if (now_ms() >= deadline_ms || sig_count >= 2)
			break;
		char prefs[16], hstr[16];
		snprintf(prefs, sizeof(prefs), "%d", PREF_FIRST + p);
		snprintf(hstr, sizeof(hstr), "0x%x", handle_for_pref(PREF_FIRST + p));
		const char *protos[3] = { "ip", "ipv6", NULL };
		for (int k = 0; k < 2; k++) {
			if (!(pbits[p] & (1u << k)))
				continue;
			if (now_ms() >= deadline_ms || sig_count >= 2)
				break;
			char *args[13];
			int ai = 0;
			args[ai++] = "filter"; args[ai++] = "del"; args[ai++] = "dev"; args[ai++] = IFACE;
			args[ai++] = "ingress"; args[ai++] = "protocol"; args[ai++] = (char *)protos[k];
			args[ai++] = "pref"; args[ai++] = prefs;
			args[ai++] = "handle"; args[ai++] = hstr; args[ai++] = "flower";
			args[ai] = NULL;
			run_tc(ai, args, NULL, 0);
		}
	}
}

static void setup(void)
{
	const char *mods[] = { "act_mirred", "cls_flower", "sch_ingress" };

	for (int i = 0; i < 3; i++) {
		char *argv[] = { "/sbin/insmod", (char *)mods[i], NULL };
		run_capture(argv, false, NULL, NULL, NULL);
	}
	{
		char *args[] = { "qdisc", "add", "dev", IFACE, "clsact" };
		char err[160];
		int rc = run_tc((int)(sizeof(args) / sizeof(args[0])), args, err, sizeof(err));
		if (rc == 0)
			clsact_owned = 1;
		else if (!strstr(err, "File exists"))
			logmsg("setup: qdisc add clsact failed rc=%d: %.120s", rc, err);
	}
	sweep_prefs(now_ms() + 10000);
	if (clsact_present() != 1)
		logmsg("setup: WARNING clsact not confirmed present on %s", IFACE);
}

static void cleanup(void)
{
	/* Hard 3-second total budget, well inside procd term_timeout=10. */
	int64_t dl = now_ms() + 3000;
	int saved_timeout = cmd_timeout_ms;

	in_cleanup = 1;
	g_cleanup_deadline_ms = dl;
	cmd_timeout_ms = 800;
	/* If we created clsact ourselves, deleting clsact in ONE command removes
	 * every filter below it immediately (fast even with slow tc / many rules),
	 * well inside budget.  If clsact pre-existed (clsact_owned == 0), delete
	 * ONLY our own handles via sweep_prefs and leave clsact in place. */
	if (clsact_owned && sig_count < 2) {
		char *args[] = { "qdisc", "del", "dev", IFACE, "clsact" };
		int rc = run_tc((int)(sizeof(args) / sizeof(args[0])), args, NULL, 0);
		if (rc != 0 && now_ms() < dl)
			sweep_prefs(dl);
	} else {
		sweep_prefs(dl);
	}
	clsact_owned = 0;
	cmd_timeout_ms = saved_timeout;
	g_cleanup_deadline_ms = 0;
	in_cleanup = 0;
	logmsg("stop (add=%lu del=%lu fail=%lu full=%lu evict=%lu)", n_add, n_del,
	       n_fail, n_full, n_evict);
}

static void on_sig(int sig)
{
	(void)sig;
	sig_count++;
	stopping = 1;
}

static int open_packet_socket(void)
{
	struct sockaddr_ll sll;
	int rcvbuf = 8 * 1024 * 1024;
	int fd = socket(AF_PACKET, SOCK_RAW | SOCK_CLOEXEC, htons(ETH_P_ALL));

	if (fd < 0)
		return -1;
	memset(&sll, 0, sizeof(sll));
	sll.sll_family = AF_PACKET;
	sll.sll_protocol = htons(ETH_P_ALL);
	sll.sll_ifindex = if_nametoindex(IFACE);
	if (!sll.sll_ifindex || bind(fd, (struct sockaddr *)&sll, sizeof(sll)) < 0) {
		close(fd);
		return -1;
	}
	if (setsockopt(fd, SOL_SOCKET, SO_RCVBUFFORCE, &rcvbuf, sizeof(rcvbuf)) < 0)
		(void)setsockopt(fd, SOL_SOCKET, SO_RCVBUF, &rcvbuf, sizeof(rcvbuf));
	return fd;
}

int main(int argc, char **argv)
{
	int lfd;
	int fd;
	uint32_t ifindex;

	for (int i = 0; i < MAX_FLOWS; i++) {
		flows[i].pref = -1;
		flows[i].chain = -1;
	}
	for (int i = 0; i < HBUCKETS; i++) hash_head[i] = -1;
	for (int i = 0; i < PREF_COUNT; i++) pref_owner[i] = 0;

	/* Handle --version before taking the lock or creating files: querying
	 * the version while the daemon is running must work and print to stdout. */
	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--version")) {
			printf("x3-offloadd %s\n", DAEMON_VERSION);
			return 0;
		}
		if (!strcmp(argv[i], "--help")) {
			printf("Usage: x3-offloadd [--single] [--diag] [--version] [--help] [min_tcp 0..48]\n");
			return 0;
		}
	}

	openlog("x3-offloadd", LOG_PID | LOG_NDELAY, LOG_DAEMON);
	/* Single-instance guard: a manually started second daemon would fight
	 * over the pref range and delete the other instance's rules. */
	lfd = open("/var/run/x3-offloadd.lock", O_CREAT | O_RDWR | O_CLOEXEC, 0600);
	if (lfd >= 0 && flock(lfd, LOCK_EX | LOCK_NB) < 0) {
		logmsg("another x3-offloadd instance holds /var/run/x3-offloadd.lock; exiting");
		fprintf(stderr, "x3-offloadd: another instance is running\n");
		return 1;
	}

	{
		/* optional config: /etc/x3-offloadd.conf (min_tcp, min_udp, single, diag, collapse_mbps, collapse_secs) */
		FILE *cf = fopen(CONF_PATH, "r");
		if (cf) {
			char line[128];
			while (fgets(line, sizeof(line), cf)) {
				char *h = strchr(line, '#');
				if (h) *h = 0;
				char *eq = strchr(line, '=');
				if (!eq) continue;
				*eq = 0;
				char *k = line, *v = eq + 1;
				while (*k == ' ' || *k == '\t') k++;
				while (*v == ' ' || *v == '\t') v++;
				char *ke = k + strlen(k);
				while (ke > k && (ke[-1] == ' ' || ke[-1] == '\t')) *--ke = 0;
				char *ve = v + strlen(v);
				while (ve > v && (ve[-1] == ' ' || ve[-1] == '\t' ||
						  ve[-1] == '\r' || ve[-1] == '\n')) *--ve = 0;
				char *end = NULL;
				long lv;
				errno = 0;
				lv = strtol(v, &end, 10);
				if (errno == ERANGE || end == v || *end != 0 ||
				    lv < INT_MIN || lv > INT_MAX)
					continue;   /* malformed / non-numeric / out-of-range */
				int iv = (int)lv;
				if (!strcmp(k, "min_tcp") && iv >= 0 && iv <= PREF_COUNT) min_tcp = iv;
				else if (!strcmp(k, "min_udp") && iv >= 0 && iv <= PREF_COUNT) min_udp = iv;
				else if (!strcmp(k, "single") && (iv == 0 || iv == 1)) single_guard = iv ? true : false;
				else if (!strcmp(k, "diag") && (iv == 0 || iv == 1)) diag = iv;
				else if (!strcmp(k, "collapse_mbps") && iv >= 10 && iv < UNLOCK_MBPS) guard_mbps = iv;
				else if (!strcmp(k, "collapse_secs") && iv >= 1 && iv <= 30) guard_secs = iv;
				else if (!strcmp(k, "cooldown_secs") && iv >= 10 && iv <= 3600) guard_cooldown = iv;
			}
			fclose(cf);
		}
	}
	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--single")) { single_guard = true; min_tcp = 1; }
		else if (!strcmp(argv[i], "--diag")) diag = 1;
		else if (argv[i][0] == '-') {
			logmsg("ignoring unknown option '%s'", argv[i]);
			fprintf(stderr, "x3-offloadd: ignoring unknown option '%s'\n", argv[i]);
		} else {
			char *end = NULL;
			long v;
			errno = 0;
			v = strtol(argv[i], &end, 10);
			if (errno != ERANGE && end && end != argv[i] && *end == 0 && v >= 0 && v <= PREF_COUNT)
				min_tcp = (int)v;
			else {
				logmsg("ignoring invalid/out-of-range min_tcp argument '%s'", argv[i]);
				fprintf(stderr, "x3-offloadd: invalid min_tcp argument '%s'\n", argv[i]);
			}
		}
	}
	if (min_tcp < 0) min_tcp = 0;
	if (min_tcp > PREF_COUNT) min_tcp = PREF_COUNT;
	if (min_udp < 0) min_udp = 0;
	if (min_udp > PREF_COUNT) min_udp = PREF_COUNT;

	signal(SIGPIPE, SIG_IGN);
	{
		struct sigaction sa;
		memset(&sa, 0, sizeof(sa));
		sa.sa_handler = on_sig;
		sigaction(SIGTERM, &sa, NULL);
		sigaction(SIGINT, &sa, NULL);
		signal(SIGHUP, SIG_IGN);
	}
	{
		FILE *pf = fopen("/sys/module/airoha_eth/parameters/x3_ipv6_offload", "r");
		if (pf) {
			int v = 1;
			if (fscanf(pf, "%d", &v) == 1)
				ipv6_enabled = v ? 1 : 0;
			fclose(pf);
		}
	}

	setup();
	ifindex = if_nametoindex(IFACE);
	fd = open_packet_socket();
	if (fd < 0) {
		logmsg("AF_PACKET socket/bind %s failed: %s", IFACE, strerror(errno));
		cleanup();
		return 1;
	}
	g_packet_fd = fd;

	refresh_sta(now_s());
	log_aps_if_changed();
	{
		char aps[512] = "";
		for (int i = 0; i < n_aps; i++) {
			if (i) strncat(aps, ",", sizeof(aps) - strlen(aps) - 1);
			strncat(aps, ap_list[i], sizeof(aps) - strlen(aps) - 1);
		}
		logmsg("start v%s iface=%s aps=%s pref=%d-%d threshold=%llu ttl=%d min_tcp=%d min_udp=%d single_guard=%d guard_min=%d guard_secs=%d cooldown=%d diag=%d ipv6=%d",
		       DAEMON_VERSION, IFACE, aps, PREF_FIRST, PREF_LAST,
		       (unsigned long long)THRESHOLD, RULE_TTL, min_tcp, min_udp,
		       single_guard ? 1 : 0, guard_mbps, guard_secs, guard_cooldown, diag, ipv6_enabled);
	}
	last_tick_ms = 0;
	{
		uint8_t buf[2048];
		unsigned long ev_err = 0;
		int t = now_s();

		while (!stopping) {
			struct pollfd pfd;
			int pr;

			if (fd < 0) {
				usleep(200000);
				fd = open_packet_socket();
				g_packet_fd = fd;
				if (fd >= 0) {
					ifindex = if_nametoindex(IFACE);
					logmsg("packet socket re-opened (ifindex=%u)", ifindex);
				}
				continue;
			}
			pfd.fd = fd;
			pfd.events = POLLIN;
			pfd.revents = 0;
			pr = poll(&pfd, 1, 100);
			t = now_s();
			if (pr < 0) {
				if (errno == EINTR)
					continue;
				logmsg("poll failed: %s", strerror(errno));
				usleep(50000);
				continue;
			}
			if (pr > 0 && (pfd.revents & (POLLERR | POLLHUP | POLLNVAL))) {
				int so_err = 0;
				socklen_t sl = sizeof(so_err);
				uint32_t cur = if_nametoindex(IFACE);

				getsockopt(fd, SOL_SOCKET, SO_ERROR, &so_err, &sl);
				if (pfd.revents & POLLNVAL) {
					logmsg("packet socket invalid (revents=0x%x); exiting",
					       pfd.revents);
					stopping = 1;
					break;
				}
				if (cur == 0 || cur != ifindex) {
					logmsg("packet socket event (revents=0x%x err=%d): ifindex %u -> %u; rebuilding",
					       pfd.revents, so_err, ifindex, cur);
					close(fd);
					fd = -1;
					ifindex = cur;
					usleep(50000);
					fd = open_packet_socket();
					g_packet_fd = fd;
					if (fd >= 0) {
						ifindex = if_nametoindex(IFACE);
						logmsg("packet socket re-opened (ifindex=%u)", ifindex);
					}
					continue;
				}
				ev_err++;
				if (ev_err <= 3 || (ev_err % 200) == 0)
					logmsg("packet socket error (revents=0x%x err=%d %s, count=%lu); clearing",
					       pfd.revents, so_err,
					       so_err ? strerror(so_err) : "-", ev_err);
				{
					ssize_t n = recv(fd, buf, sizeof(buf), MSG_DONTWAIT);
					(void)n;
				}
				usleep(2000);
			}
			if (pr > 0 && (pfd.revents & POLLIN) && fd >= 0) {
				for (int i = 0; i < 1024; i++) {
					struct sockaddr_ll from;
					socklen_t fl = sizeof(from);
					ssize_t n;

					memset(&from, 0, sizeof(from));
					n = recvfrom(fd, buf, sizeof(buf), MSG_DONTWAIT,
						     (struct sockaddr *)&from, &fl);
					if (n < 0) {
						if (errno == EINTR)
							continue;
						break;
					}
					if (n == 0)
						break;
					if (from.sll_pkttype == PACKET_OUTGOING)
						continue;	/* frames we sent ourselves */
					handle_frame(buf, (int)n, t);
				}
			}
			{
				int64_t tms = now_ms();
				if (tms - last_tick_ms >= TICK_MS) {
					last_tick_ms = tms;
					tick((int)(tms / 1000));
				}
			}
		}
	}
	cleanup();
	if (fd >= 0)
		close(fd);
	return 0;
}
