/* What the scribe asks of the speech engine: open a model, and turn sound at 16 kHz into words. */
#include "transcribe.h"
#include <stdint.h>
#include <string.h>
#ifdef __linux__
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

static void quiet(transcribe_log_level level, const char *text, void *user) { (void)level; (void)text; (void)user; }

/* The model stays mapped from its file, so what is not in use costs no memory. 0 when it cannot be read. */
uint64_t scribe_open(const char *path, int32_t threads) {
    transcribe_log_set(quiet, 0);
    if (transcribe_init_backends_default() != TRANSCRIBE_OK) return 0;
    struct transcribe_model_load_params m;
    struct transcribe_session_params s;
    transcribe_model_load_params_init(&m);
    transcribe_session_params_init(&s);
    m.backend = TRANSCRIBE_BACKEND_CPU;
    s.n_threads = threads;
    struct transcribe_session *session = 0;
    if (transcribe_open(path, &m, &s, &session) != TRANSCRIBE_OK) return 0;
    return (uint64_t)(uintptr_t)session;
}

/* How many bytes of words there are, of which as many as fit are in `out`; less than 0 when it failed. */
int64_t scribe_run(uint64_t session, const float *pcm, uint64_t n, uint8_t *out, uint64_t room) {
    struct transcribe_session *s = (struct transcribe_session *)(uintptr_t)session;
    struct transcribe_run_params p;
    transcribe_run_params_init(&p);
    p.timestamps = TRANSCRIBE_TIMESTAMPS_NONE;
    if (transcribe_run(s, pcm, (int)n, &p) != TRANSCRIBE_OK) return -1;
    const char *text = transcribe_full_text(s);
    size_t size = text ? strlen(text) : 0;
    memcpy(out, text, size < room ? size : room);
    return (int64_t)size;
}

/* Takes only the time that nothing else on the machine wants: SCHED_IDLE, which musl does not pass on by itself. */
void scribe_idle(void) {
#ifdef __linux__
    int none = 0;
    setpriority(PRIO_PROCESS, 0, 19);
    syscall(SYS_sched_setscheduler, 0, 5, &none);
#endif
}
