/* zyperos-kit: lavori in background per le interfacce SDL. REGOLA: mai system()/popen bloccante dentro il gestore di un tasto
 * (rifare un'icona con python3 sulla R36S = mezzo secondo di schermo fermo a ogni pressione).
 *
 *     zy_job_run("python3 make_icon.py ...");     // parte subito e torna subito; se ne sta girando uno, questo parte dopo (l'ultimo vince)
 *     // nel ciclo principale, dopo ogni fotogramma:
 *     if (zy_job_poll()) ricarica_icona();        // 1 una sola volta quando il lavoro e' finito (e non ce n'e' un altro in coda)
 *     zy_job_busy()                               // 1 finche' gira o e' in coda (per mostrare "..." o per non uscire)
 * zy_loop_wait (draw.h) controlla gia' zy_job_busy(): finche' un lavoro gira il ciclo si risveglia ogni 40 ms per accorgersene. */
#ifndef ZY_JOB_H
#define ZY_JOB_H
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <sys/types.h>
#include <sys/wait.h>

static pid_t zy_job_pid = 0;
static char zy_job_next[1024];

static void zy_job_spawn(const char *cmd) {
    pid_t p = fork();
    if (p == 0) { execl("/bin/sh", "sh", "-c", cmd, (char *)NULL); _exit(127); }
    zy_job_pid = p > 0 ? p : 0;
}
static void zy_job_run(const char *cmd) {
    if (zy_job_pid) { snprintf(zy_job_next, sizeof zy_job_next, "%s", cmd); return; }   /* in coda: l'ultimo vince */
    zy_job_spawn(cmd);
}
static int zy_job_busy(void) { return zy_job_pid != 0 || zy_job_next[0]; }
/* 1 quando un lavoro e' appena finito e non ce n'e' un altro in coda */
static int zy_job_poll(void) {
    if (!zy_job_pid) return 0;
    int st; pid_t r = waitpid(zy_job_pid, &st, WNOHANG);
    if (r == 0) return 0;
    zy_job_pid = 0;
    if (zy_job_next[0]) { char c[1024]; snprintf(c, sizeof c, "%s", zy_job_next); zy_job_next[0] = 0; zy_job_spawn(c); return 0; }
    return 1;
}
#endif
