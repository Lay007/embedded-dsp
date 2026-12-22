#include "backend.h"
#include <stdio.h>
#include <string.h>

#if defined(__clang__)
#define COMPILER "clang " __clang_version__
#elif defined(__GNUC__)
#define COMPILER "gcc " __VERSION__
#elif defined(_MSC_VER)
#define TEXT(x) #x
#define EXPAND(x) TEXT(x)
#define COMPILER "msvc " EXPAND(_MSC_FULL_VER)
#endif

/* The analyzer needs this: sanitizer builds omit the SMLALD probe. */
#ifdef EXP005_SANITIZE
#define SANITIZERS "true"
#else
#define SANITIZERS "false"
#endif

int main(int argc, char **argv)
{
    const bool control = argc > 1 && !strcmp(argv[1], "--negative-control");
    printf("{\"type\":\"begin\",\"experiment\":5,\"protocol\":2,\"platform\":\"host\","
           "\"mode\":\"%s\",\"compiler\":\"%s\",\"sanitizers\":%s,\"fixture_sha256\":\"%s\"}\n",
           control ? "negative_control" : "checks", COMPILER, SANITIZERS, fixture_sha256);
    const bool ok = control ? run_negative_control() : run_checks();
    printf("{\"type\":\"end\",\"pass\":%s}\n", ok ? "true" : "false");
    return ok ? 0 : 1;
}
