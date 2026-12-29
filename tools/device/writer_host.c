// Host-only shim for Mu's O1RamLogLib.c. No device addresses or firmware services.
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t UINT8;
typedef uint32_t UINT32;
typedef uint64_t UINT64;
typedef uintptr_t UINTN;
typedef int BOOLEAN, EFI_STATUS, EFI_PARITY_TYPE, EFI_STOP_BITS_TYPE;
#define VOID void
#define IN
#define OUT
#define STATIC static
#define EFIAPI
#define EFI_SUCCESS 0
#define EFI_UNSUPPORTED 3
#define FALSE 0

// Deliberately small so a short synthetic trace can overwrite the oldest bytes.
_Alignas(8) static UINT8 region[12 + 128] = {0xa5};
#ifndef ZERO_BASE
#define ZERO_BASE 0
#endif
#ifndef ZERO_SIZE
#define ZERO_SIZE 0
#endif
#define FixedPcdGet64(key) (ZERO_BASE ? 0 : (UINTN)region)
#define FixedPcdGet32(key) (ZERO_SIZE ? 0 : sizeof(region))
#define ArmGetInterruptState() FALSE
#define ArmDisableInterrupts() ((void)0)
#define ArmEnableInterrupts() ((void)0)
#define WriteBackDataCacheRange(ptr, size) ((void)0)
#define ArmDataSynchronizationBarrier() ((void)0)
#define MemoryFence() ((void)0)
#include "O1RamLogLib.c"

int main(int argc, char **argv) {
    UINT8 chunk[17];
    size_t n;
    // SEC exception handling may write before normal serial initialization.
    if (argc > 1 && (argc != 2 || strcmp(argv[1], "--before-init") != 0))
        return 2;
    if (argc == 1 && SerialPortInitialize() != EFI_SUCCESS)
        return 1;
    while ((n = fread(chunk, 1, sizeof(chunk), stdin)) != 0) {
        if (SerialPortWrite(chunk, n) != n)
            return 1;
    }
    return ferror(stdin) || fwrite(region, 1, sizeof(region), stdout) != sizeof(region);
}
