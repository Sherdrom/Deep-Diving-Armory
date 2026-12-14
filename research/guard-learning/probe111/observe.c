// Query only the owned PID. Do not spawn monitoring utilities or persist open-file names.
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
        // libproc can report ESRCH before wait4 on macOS. Verify via BSD's PID table.
        struct kinfo_proc k={0};
        size_t len=sizeof k;
        int mib[]={CTL_KERN,KERN_PROC,KERN_PROC_PID,pid};
        if (sysctl(mib,4,&k,&len,NULL,0)!=0) return -100-errno;
        if (!len) return 1;
        if (len!=sizeof k || k.kp_proc.p_pid!=pid || k.kp_eproc.e_ppid!=getpid() ||
            k.kp_proc.p_stat!=SZOMB) return -101;
        v[0]=pid; v[1]=k.kp_eproc.e_ppid; v[2]=SZOMB;
        v[3]=k.kp_proc.p_starttime.tv_sec*1000000LL+k.kp_proc.p_starttime.tv_usec;
        return 2;
    }
    v[0]=b.pbi_pid; v[1]=b.pbi_ppid; v[2]=b.pbi_status;
    v[3]=b.pbi_start_tvsec*1000000LL+b.pbi_start_tvusec;
    if (b.pbi_pid!=pid || b.pbi_ppid!=getpid() || b.pbi_uid!=getuid()) return -2;
    if (b.pbi_status==SZOMB) return 2;
    if (proc_pidpath(pid,path,PROC_PIDPATHINFO_MAXSIZE)<=0) return -300-errno;
    pid_t kids[16];
    errno=0;
    v[4]=proc_listchildpids(pid,kids,sizeof kids);
    if (v[4]!=0) return -400-errno;
    struct proc_fdinfo files[8192];
    n=proc_pidinfo(pid,PROC_PIDLISTFDS,0,files,sizeof files);
    if (n<=0 || n>=sizeof files || n%sizeof(*files)) return -500-errno;
    v[5]=n/sizeof(*files);
    for (int i=0;i<v[5];++i) {
        if (files[i].proc_fdtype==PROX_FDTYPE_SOCKET) {
            struct socket_fdinfo s;
            if (proc_pidfdinfo(pid,files[i].proc_fd,PROC_PIDFDSOCKETINFO,&s,sizeof s)!=sizeof s) return -600-errno;
            if (s.psi.soi_family==AF_INET || s.psi.soi_family==AF_INET6) v[6]++;
            else v[7]++;
        }
    }
    return 0;
}
