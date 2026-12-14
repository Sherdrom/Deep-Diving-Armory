// Query only the owned PID. Never store file names. Negative codes name a failed operation.
// v[8..11] keep syscall errno, fallback errno, returned structure size and expected size.
#include <libproc.h>
#include <sys/socket.h>
#include <sys/proc.h>
#include <sys/proc_info.h>
#include <errno.h>
#include <sys/sysctl.h>
#include <unistd.h>
#include <stdint.h>
#include <string.h>

int inspect_child(int pid,char *path,int64_t *v) {
    struct proc_bsdinfo b;
    errno=0;
    int n=proc_pidinfo(pid,PROC_PIDTBSDINFO,0,&b,sizeof b);
    if (n!=sizeof b) {
        v[8]=errno;
        struct kinfo_proc k={0};
        size_t len=sizeof k;
        int mib[]={CTL_KERN,KERN_PROC,KERN_PROC_PID,pid};
        errno=0;
        if (sysctl(mib,4,&k,&len,NULL,0)!=0) { v[9]=errno; return -10; }
        if (!len) return 1;
        v[10]=len; v[11]=sizeof k;
        if (len!=sizeof k) return -11;
        v[0]=k.kp_proc.p_pid; v[1]=k.kp_eproc.e_ppid; v[2]=k.kp_proc.p_stat;
        v[3]=k.kp_proc.p_starttime.tv_sec*1000000LL+k.kp_proc.p_starttime.tv_usec;
        if (v[0]!=pid) return -12;
        if (v[1]!=getpid()) return -13;
        if (v[2]!=SZOMB) return -14;
        return 2;
    }
    v[0]=b.pbi_pid; v[1]=b.pbi_ppid; v[2]=b.pbi_status;
    v[3]=b.pbi_start_tvsec*1000000LL+b.pbi_start_tvusec;
    if (b.pbi_pid!=pid) return -21;
    if (b.pbi_ppid!=getpid()) return -22;
    if (b.pbi_uid!=getuid()) return -23;
    if (b.pbi_status==SZOMB) return 2;
    errno=0;
    if (proc_pidpath(pid,path,PROC_PIDPATHINFO_MAXSIZE)<=0) { v[8]=errno; return -30; }
    pid_t kids[16];
    errno=0;
    v[4]=proc_listchildpids(pid,kids,sizeof kids);
    if (v[4]!=0) { v[8]=errno; return v[4]<0 ? -40 : -41; }
    struct proc_fdinfo files[8192];
    errno=0;
    n=proc_pidinfo(pid,PROC_PIDLISTFDS,0,files,sizeof files);
    if (n<=0 || n>=sizeof files || n%sizeof(*files)) { v[8]=errno; return -50; }
    v[5]=n/sizeof(*files);
    for (int i=0;i<v[5];++i) {
        if (files[i].proc_fdtype==PROX_FDTYPE_SOCKET) {
            struct socket_fdinfo s;
            errno=0;
            if (proc_pidfdinfo(pid,files[i].proc_fd,PROC_PIDFDSOCKETINFO,&s,sizeof s)!=sizeof s) {
                v[8]=errno; return -60;
            }
            if (s.psi.soi_family==AF_INET || s.psi.soi_family==AF_INET6) v[6]++;
            else v[7]++;
        }
    }
    return 0;
}
