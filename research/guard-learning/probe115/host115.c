// Private x64 host. Only the parent owns the write end of the control pipe.
#include <unistd.h>
#include <fcntl.h>
#include <poll.h>
#include <stdlib.h>
#include <pthread.h>
#include <time.h>
#include <stdio.h>
#include <errno.h>
#include <math.h>
#include <string.h>
#include <stdatomic.h>
#include <sys/stat.h>
#include <dirent.h>
#include <CommonCrypto/CommonDigest.h>
#define main managed_entry
#include "host.c"
#undef main

static int channel;
static pid_t owner;
static double cold, hard;
enum { BOOT, STAGED, OFFER, RELEASED };
static atomic_int phase;
static double now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) _exit(124);
    return t.tv_sec+t.tv_nsec/1e9;
}
static void *cutoff(void *ignored) {
    struct pollfd p={.fd=channel,.events=POLLIN};
    double end=cold;
    for (;;) {
        if (now()>=end) _exit(124);
        if (getppid()!=owner) _exit(125);
        int n=poll(&p,1,20);
        if (n<0 && errno==EINTR) continue;
        if (n<0) _exit(126);
        if (n) {
            char c;
            if (read(channel,&c,1)!=1 || now()>=end) _exit(125);
            if (c=='S' && atomic_load(&phase)==BOOT) {
                end=hard;
                atomic_store(&phase,STAGED);
            } else if (c=='R' && atomic_load(&phase)==OFFER) {
                atomic_store(&phase,RELEASED);
            } else _exit(125);
        }
    }
}
static void wait_phase(int value,double until) {
    while (atomic_load(&phase)!=value) {
        if (now()>=until || getppid()!=owner) _exit(124);
        usleep(1000);
    }
}
static void flush_capture(char *events,char *runtime) {
    DIR *dir=opendir("../capture");
    if (!dir) _exit(127);
    struct dirent *e;
    while ((e=readdir(dir))) {
        const char *name=e->d_name;
        if (!strcmp(name,".") || !strcmp(name,"..")) continue;
        int fd=openat(dirfd(dir),name,O_RDWR|O_NOFOLLOW);
        struct stat sb;
        if (fd<0 || fstat(fd,&sb) || !S_ISREG(sb.st_mode) || sb.st_nlink!=1 || fsync(fd)) _exit(127);
        char *out=!strcmp(name,"events.jsonl") ? events : !strcmp(name,"runtime.jsonl") ? runtime : NULL;
        if (out) {
            unsigned char buf[32768],digest[CC_SHA256_DIGEST_LENGTH];
            CC_SHA256_CTX ctx;
            CC_SHA256_Init(&ctx);
            ssize_t n;
            while ((n=read(fd,buf,sizeof buf))>0) CC_SHA256_Update(&ctx,buf,(CC_LONG)n);
            if (n<0 || !sb.st_size) _exit(127);
            CC_SHA256_Final(digest,&ctx);
            for (int i=0;i<CC_SHA256_DIGEST_LENGTH;i++) sprintf(out+2*i,"%02x",digest[i]);
        }
        if (close(fd)) _exit(127);
    }
    if (closedir(dir) || !*events || !*runtime) _exit(127);
}
static void publish(const char *path,const char *game,const char *nonce,const char *ev,const char *raw) {
    int fd=open("offer.tmp",O_WRONLY|O_CREAT|O_EXCL,0600);
    if (getppid()!=owner || now()>=hard || fd<0 ||
        dprintf(fd,"%d %d %s %s %.9f %.9f %.9f %s %s 0\n",getpid(),owner,game,nonce,now(),cold,hard,ev,raw)<0 ||
        fsync(fd) || close(fd) || renamex_np("offer.tmp",path,RENAME_EXCL)) _exit(127);
}
int main(int argc,char **argv) {
    if (!getenv("COLD") || !getenv("HARD") || !getenv("OWNER") || !getenv("GAME") || !getenv("CHALLENGE")) return 122;
    char *nonce=strdup(getenv("CHALLENGE")),*game=strdup(getenv("GAME"));
    owner=atoi(getenv("OWNER"));
    cold=strtod(getenv("COLD"),NULL);
    hard=strtod(getenv("HARD"),NULL);
    if (!nonce || !game || strlen(nonce)!=64 || !*game || owner!=getppid() || owner<=1 ||
        !isfinite(cold) || !isfinite(hard) || cold<=now() || cold>now()+180 || hard<=cold || hard>now()+590) return 122;
    channel=dup(STDIN_FILENO);
    int null=open("/dev/null",O_RDONLY);
    if (channel<0 || null<0 || dup2(null,STDIN_FILENO)<0) return 122;
    close(null);
    pthread_t worker;
    if (pthread_create(&worker,NULL,cutoff,NULL)) return 122;
    int fd=open("guard.tmp",O_WRONLY|O_CREAT|O_EXCL,0600);
    if (fd<0 || dprintf(fd,"%d %.9f %.9f %.9f\n",getpid(),now(),cold,hard)<0 ||
        fsync(fd) || close(fd) || renamex_np("guard.tmp","guard.ready",RENAME_EXCL)) return 122;
    int rc=managed_entry(argc,argv);
    if (rc!=0) return rc;
    wait_phase(STAGED,cold);
#ifdef NEGATIVE
    if (getenv("EARLY")) return 0;
#endif
    char events[65]={0},runtime[65]={0};
    flush_capture(events,runtime);
    atomic_store(&phase,OFFER);
    publish("exit.ready",game,nonce,events,runtime);
    wait_phase(RELEASED,hard);
#ifdef NEGATIVE
    if (getenv("HANG")) for (;;) pause();
#endif
    publish("exit.ack",game,nonce,events,runtime);
    return 0;
}
