#include <windows.h>

static const char message[] = "legacy-ready";
static const char *message_ptr = message;

__declspec(dllexport) int Run(const char *input, char *output, int outputCap) {
    if (output == NULL || outputCap < 16) return 1;
    lstrcpynA(output, message_ptr, outputCap);
    return 0;
}
