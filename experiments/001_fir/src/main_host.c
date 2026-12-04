#include "backend.h"
#include <stdio.h>

int main(void)
{
    printf("{\"type\":\"begin\",\"experiment\":1,\"protocol\":1,\"platform\":\"host\","
           "\"compiler\":\"%s\",\"fixture_sha256\":\"%s\"}\n", __VERSION__, EXP001_FIXTURE_SHA);
    const bool api_ok = run_api_checks();
    const bool suite_ok = run_suite();
    const bool ok = api_ok && suite_ok;
    printf("{\"type\":\"end\",\"pass\":%s}\n", ok ? "true" : "false");
    return ok ? 0 : 1;
}
