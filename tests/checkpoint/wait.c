// SPDX-License-Identifier: GPL-2.0-only
// Isolate interrupted waits from the JS engine and the Web server.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <sys/time.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t interrupted;
static int channel[2];

static void mark(int signo)
{
    (void)signo;
    interrupted = 1;
}

static void *writer(void *unused)
{
    (void)unused;
    const struct timespec pause = { .tv_nsec = 200000000 };
    nanosleep(&pause, NULL);
    if (write(channel[1], "x", 1) != 1)
        _exit(4);
    return NULL;
}

// A pipe read should restart only with SA_RESTART. A timed sleep should
// always report EINTR when a user handler runs.
static int check_waits(void)
{
    for (int restart = 0; restart <= 1; ++restart) {
        struct sigaction action = { .sa_handler = mark, .sa_flags = restart ? SA_RESTART : 0 };
        sigemptyset(&action.sa_mask);
        if (sigaction(SIGALRM, &action, NULL) || pipe(channel))
            return 1;
        pthread_t thread;
        sigset_t block, old;
        sigemptyset(&block);
        sigaddset(&block, SIGALRM);
        if (pthread_sigmask(SIG_BLOCK, &block, &old) ||
            pthread_create(&thread, NULL, writer, NULL) ||
            pthread_sigmask(SIG_SETMASK, &old, NULL))
            return 2;
        interrupted = 0;
        struct itimerval alarm = { .it_value.tv_usec = 50000 };
        if (setitimer(ITIMER_REAL, &alarm, NULL))
            return 3;
        char byte = 0;
        ssize_t n = read(channel[0], &byte, 1);
        if (!interrupted || (restart ? n != 1 || byte != 'x' : n != -1 || errno != EINTR))
            return 5;
        if (pthread_join(thread, NULL))
            return 6;
        close(channel[0]);
        close(channel[1]);
        interrupted = 0;
        const struct timespec delay = { .tv_sec = 1 };
        if (setitimer(ITIMER_REAL, &alarm, NULL) ||
            nanosleep(&delay, NULL) != -1 || errno != EINTR || !interrupted)
            return 7;
    }
    return 0;
}

static void *worker(void *arg)
{
    const char *mode = arg;
    const struct timespec pause = { .tv_nsec = 50000000 };
    int fd = open("ready", O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0)
        _exit(8);
    close(fd);
    while (access("go", F_OK) != 0) {
        if (!strcmp(mode, "sleep"))
            nanosleep(&pause, NULL);
    }
    return NULL;
}

int main(int argc, char **argv)
{
    if (argc == 1)
        return check_waits();
    if (argc != 2)
        return 9;
    if (!strcmp(argv[1], "single")) {
        worker(argv[1]);
        return 0;
    }
    if (strcmp(argv[1], "sleep") && strcmp(argv[1], "running"))
        return 9;
    pthread_t thread;
    if (pthread_create(&thread, NULL, worker, argv[1]))
        return 10;
    return pthread_join(thread, NULL);
}
