// Dedicated in-process cutoff, independent of managed progress and parent signal delivery.
#include <unistd.h>
#include <fcntl.h>
#include <poll.h>
#include <stdlib.h>
#include <pthread.h>
#include <time.h>
#include <stdio.h>
#include <errno.h>
#include <math.h>
#ifndef FIXTURE
#define main managed_entry
#include "host.c"
#undef main
#endif
static int channel;
static double cold, hard;
static double now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) _exit(124);
    return t.tv_sec+t.tv_nsec/1e9;
}
static void *cutoff(void *unused) {
    struct pollfd p={.fd=channel,.events=POLLIN};
    double end=cold;
    for (;;) {
        if (now()>=end) _exit(124);
        int n=poll(&p,1,20);
        if (n<0 && errno==EINTR) continue;
        if (n<0) _exit(126);
        if (n>0) {
            char c;
            if (read(channel,&c,1)!=1 || c!='S' || now()>=end || end==hard) _exit(125);
            end=hard;
        }
    }
}
int main(int argc,char **argv) {
    if (!getenv("COLD") || !getenv("HARD")) return 122;
    cold=strtod(getenv("COLD"),NULL);
    hard=strtod(getenv("HARD"),NULL);
    if (!isfinite(cold) || !isfinite(hard) || cold<=now() || cold>now()+180 || hard<cold || hard>now()+590) return 122;
    channel=dup(STDIN_FILENO);
    int null=open("/dev/null",O_RDONLY);
    if (channel<0 || null<0 || dup2(null,STDIN_FILENO)<0) return 122;
    close(null);
    pthread_t worker;
    if (pthread_create(&worker,NULL,cutoff,NULL)) return 122;
    int fd=open("guard.ready",O_WRONLY|O_CREAT|O_EXCL,0600);
    if (fd<0 || dprintf(fd,"%d %.9f %.9f %.9f\n",getpid(),now(),cold,hard)<0) return 122;
    close(fd);
#ifdef FIXTURE
    if (argc!=2) return 122;
    if (argv[1][0]=='q') { usleep(250000); return 0; }
    for (;;) pause();
#else
    return managed_entry(argc,argv);
#endif
}
