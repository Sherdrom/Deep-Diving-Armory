// Private self-contained .NET 8 host. Only the Probe assembly is an entry point.
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    char *exe = realpath("./Probe", NULL), *root = getcwd(NULL, 0);
    char *app = realpath("./Probe.dll", NULL);
    void *lib = dlopen("./libhostfxr.dylib", RTLD_NOW | RTLD_LOCAL);
    if (!lib || !app || !root || !exe) return 111;
    int (*run)(int, const char **, const char *, const char *, const char *) =
        dlsym(lib, "hostfxr_main_startupinfo");
    if (!run) return 112;
    return run(argc, (const char **)argv, exe, root, app);
}
