// Host-only D0 experiment. No hardware, direct framebuffer drawing or firmware builds.
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef NULL
#include <Uefi.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/FrameBufferBltLib.h>

#define CopyMem memmove
#define ZeroMem(p, n) memset(p, 0, n)
#define HighBitSet32(x) ((x) ? 31 - __builtin_clz(x) : -1)
#define SetMem(p, n, v) memset(p, v, n)
#define SetMem32(p, n, v) fill(p, n, v, 4)
#define SetMem64(p, n, v) fill(p, n, v, 8)
static void fill(void *p, size_t n, UINT64 value, size_t unit) {
    for (size_t i = 0; i < n; i += unit)
        memcpy((char *)p + i, &value, unit);
}
#include "FrameBufferBltLib.c"
#include "BootVideo.h"

static EFI_BOOT_SERVICES services;
static EFI_SYSTEM_TABLE system_table;
static EFI_BOOT_SERVICES *gBS = &services;
static EFI_SYSTEM_TABLE *gST = &system_table;
EFI_GUID gEfiGraphicsOutputProtocolGuid = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
static UINT32 MmioRead32(UINTN reg);
static void MmioWrite32(UINTN reg, UINT32 value);
static unsigned delay_ms;
#define FixedPcdGet64(key) 0
#define MicroSecondDelay(us) (delay_ms += (us) / 1000)
#define ArmDataSynchronizationBarrier() ((void)0)
#include "o1.inc"
#include "video.inc"

// Model the interrupt status, never map or access real registers.
static UINT32 irq, pending, saved_mask;
static unsigned submits;
static int stuck, dispatch_on_restore;
static void (*during_poll)(void);
static UINT32 MmioRead32(UINTN reg) {
    if (reg == DPU_INTR_OFF) return saved_mask;
    if (reg != DPU_INTR_OFF + 0x24) return 0;
    if (during_poll && pending) during_poll();
    return pending;
}
static void MmioWrite32(UINTN reg, UINT32 value) {
    if (reg == DPU_INTR_OFF) saved_mask = value;
    if (reg == DPU_INTR_OFF + 0x24 && !stuck) pending &= ~value;
    if (reg == DPU_SCENE0_CTL_OFF + 8 && (value & BIT0)) {
        pending |= irq;
        ++submits;
    }
}

static EFI_TPL EFIAPI raise_tpl(EFI_TPL level) {
    assert(level == TPL_NOTIFY);
    return TPL_APPLICATION;
}
static void EFIAPI restore_tpl(EFI_TPL level) {
    assert(level == TPL_APPLICATION);
    if (dispatch_on_restore) {
        dispatch_on_restore = 0;
        O1GopRefresh(NULL, NULL);
    }
}

static EFI_GRAPHICS_OUTPUT_MODE_INFORMATION info;
static EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE mode;
static EFI_GRAPHICS_OUTPUT_PROTOCOL gop;
static enum { DIRECT, FALLBACK, NO_GOP } route;
static enum { NORMAL, WRITE_FAIL, READ_FAIL, CORRUPT } fault;
static unsigned lookups, blts;

static EFI_STATUS EFIAPI handle(EFI_HANDLE console, EFI_GUID *guid, VOID **out) {
    assert(guid == &gEfiGraphicsOutputProtocolGuid && console == gST->ConsoleOutHandle);
    ++lookups;
    if (route != DIRECT) return EFI_UNSUPPORTED;
    *out = &gop;
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI locate(EFI_GUID *guid, VOID *registration, VOID **out) {
    assert(guid == &gEfiGraphicsOutputProtocolGuid && route != DIRECT && !registration);
    ++lookups;
    if (route == NO_GOP) return EFI_NOT_FOUND;
    *out = &gop;
    return EFI_SUCCESS;
}

typedef EFI_GRAPHICS_OUTPUT_BLT_PIXEL Pixel;
static EFI_STATUS EFIAPI blt(EFI_GRAPHICS_OUTPUT_PROTOCOL *self, Pixel *pixels,
    EFI_GRAPHICS_OUTPUT_BLT_OPERATION op, UINTN sx, UINTN sy, UINTN dx, UINTN dy,
    UINTN w, UINTN h, UINTN delta) {
    ++blts;
    assert(op == EfiBltVideoToBltBuffer || op == EfiBltBufferToVideo);
    int read = op == EfiBltVideoToBltBuffer;
    if (fault == (read ? READ_FAIL : WRITE_FAIL)) return EFI_DEVICE_ERROR;
    EFI_STATUS status = O1GopBlt(self, pixels, op, sx, sy, dx, dy, w, h, delta);
    if (read && fault == CORRUPT) pixels[0].Blue ^= 1;
    return status;
}

// Only pre-map milestones are representable. The result means memory echoed
// the tile, never that a panel scanned it out or the kernel received control.
enum Stage { U1 = 1, D2 };
enum Result { CLOSED, UNAVAILABLE, WRITE_ERROR, READ_ERROR, MISMATCH, ECHO };
enum { X = 24, Y = 24, SCALE = 10, W = 13 * SCALE, H = 9 * SCALE };
static Pixel tile[H][W], echo[H][W];
static void render(enum Stage stage) {
    static const UINT8 glyphs[2][2][7] = {
        {{17,17,17,17,17,17,14}, {4,12,4,4,4,4,14}},  // U1
        {{30,17,17,17,17,17,30}, {14,17,1,2,4,8,31}}  // D2
    };
    Pixel ink = stage == U1 ? (Pixel){255,220,35,0} : (Pixel){35,185,255,0};
    memset(tile, 0, sizeof(tile));
    for (int y = 0; y < 7*SCALE; ++y)
        for (int x = 0; x < 11*SCALE; ++x) {
            int col = x / SCALE;
            if (col != 5 && (glyphs[stage-1][col/6][y/SCALE] & (16 >> (col%6))))
                tile[y+SCALE][x+SCALE] = ink;
        }
}

struct Probe { EFI_GRAPHICS_OUTPUT_PROTOCOL *output; };
static struct Probe open_probe(void) {
    VOID *output = NULL;
    EFI_GUID *guid = &gEfiGraphicsOutputProtocolGuid;
    if (!gST->ConsoleOutHandle ||
        EFI_ERROR(gBS->HandleProtocol(gST->ConsoleOutHandle, guid, &output))) {
        if (EFI_ERROR(gBS->LocateProtocol(guid, NULL, &output)))
            return (struct Probe){NULL};
    }
    return (struct Probe){output};
}

static enum Result mark(struct Probe *probe, enum Stage stage) {
    EFI_GRAPHICS_OUTPUT_PROTOCOL *out = probe->output;
    if (!out || (stage != U1 && stage != D2)) return CLOSED;
    UINT64 video[6];
    if (!out->Blt || !out->Mode || out->Mode->Mode >= out->Mode->MaxMode ||
        EFI_ERROR(DarwinBootVideoFromGop(out, video)) ||
        video[3] < X+W || video[4] < Y+H) return UNAVAILABLE;
    render(stage);
    if (out->Blt(out, &tile[0][0], EfiBltBufferToVideo, 0,0,X,Y,W,H,0) != EFI_SUCCESS)
        return WRITE_ERROR;
    memset(echo, 0xa5, sizeof(echo));
    if (out->Blt(out, &echo[0][0], EfiBltVideoToBltBuffer, X,Y,0,0,W,H,0) != EFI_SUCCESS)
        return READ_ERROR;
    return memcmp(tile, echo, sizeof(tile)) ? MISMATCH : ECHO;
}

static UINT32 *fb;
static void screen(UINT32 w, UINT32 h, UINT32 pitch) {
    UINTN size = (UINTN)pitch * h * 4, config = 0;
    fb = malloc(size);
    assert(fb);
    memset(fb, 0xa5, size);
    info = (EFI_GRAPHICS_OUTPUT_MODE_INFORMATION){
        .HorizontalResolution=w, .VerticalResolution=h, .PixelsPerScanLine=pitch,
        .PixelFormat=PixelBlueGreenRedReserved8BitPerColor };
    mode = (EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE){
        .MaxMode=1, .Info=&info, .SizeOfInfo=sizeof(info),
        .FrameBufferBase=(UINTN)fb, .FrameBufferSize=size };
    gop = (EFI_GRAPHICS_OUTPUT_PROTOCOL){.Blt=blt, .Mode=&mode};
    assert(FrameBufferBltConfigure(fb, &info, NULL, &config) == RETURN_BUFFER_TOO_SMALL);
    mFbConfig = malloc(config);
    assert(mFbConfig && FrameBufferBltConfigure(fb, &info, mFbConfig, &config) == RETURN_SUCCESS);
    mDirty = mBusy = FALSE;
    mCommandMode = TRUE;
    mConsecutiveFailures = delay_ms = submits = lookups = blts = 0;
    saved_mask = BIT13;
    irq = pending = stuck = dispatch_on_restore = 0;
    during_poll = NULL;
#ifdef JINGHU_GOP_RECOVERY
    mWriteSequence = mLastAttempt = 0;
    mTimerFailed = FALSE;
#endif
    fault = NORMAL;
}
static void release(void) {
    assert(!mBusy && saved_mask == BIT13);
    free(mFbConfig);
    free(fb);
}

// Check all bytes including row padding and reserved corner for the loader.
// Reference glyphs are independent of the bit masks in render().
static void check_frame(enum Stage stage) {
    static const char u[7][12] = {"#...#...#..", "#...#..##..", "#...#...#..",
                       "#...#...#..", "#...#...#..", "#...#...#..", ".###...###."};
    static const char d[7][12] = {"####...###.", "#...#.#...#", "#...#.....#",
                       "#...#....#.", "#...#...#..", "#...#..#...", "####..#####"};
    for (UINT32 y = 0; y < info.VerticalResolution; ++y)
        for (UINT32 x = 0; x < info.PixelsPerScanLine; ++x) {
            UINT32 expected = 0xa5a5a5a5;
            if (x >= X && x < X+W && y >= Y && y < Y+H) {
                int row = (y-Y)/SCALE, col = (x-X)/SCALE;
                expected = 0;
                if (row >= 1 && row <= 7 && col >= 1 && col <= 11 &&
                    (stage == U1 ? u[row-1][col-1] : d[row-1][col-1]) == '#')
                    expected = stage == U1 ? 0x0023dcff : 0x00ffb923;
            }
            assert(fb[(size_t)y*info.PixelsPerScanLine + x] == expected);
        }
}

static void positive(UINT32 width, UINT32 height, UINT32 pitch, int fallback) {
    screen(width, height, pitch);
    route = fallback ? FALLBACK : DIRECT;
    UINT64 video[6];
    assert(ReadBootVideo(video) == EFI_SUCCESS && lookups == (fallback ? 2u : 1u));
    assert(video[0] == (UINTN)fb && video[1] == 1 && video[2] == 4*pitch &&
           video[3] == width && video[4] == height && video[5] == 32);
    struct Probe probe = open_probe();
    assert(probe.output == &gop);
    irq = FRAME_CFG | FRAME_EOF;
    for (enum Stage s = U1; s <= D2; ++s) {
        assert(mark(&probe, s) == ECHO && mDirty);
        check_frame(s);
        O1GopRefresh(NULL, NULL);
        assert(!mDirty && !mConsecutiveFailures);
    }
    assert(submits == 2 && blts == 4);
    probe.output = NULL; // Seal before the first final memory map, even if EBS retries.
    unsigned before = lookups;
    assert(mark(&probe, D2) == CLOSED && mark(&probe, U1) == CLOSED);
    assert(blts == 4 && lookups == before);
    printf("%ux%u pitch=%u U1/D2 pixels, padding, video, mock refresh and seal OK\n",
           width, height, pitch);
    release();
}

static void failures(void) {
    screen(640,480,672);
    route = NO_GOP;
    UINT64 video[6], empty[6] = {0};
    for (unsigned serial = 0; serial < 2; ++serial) {
        gST->ConsoleOutHandle = serial ? &services : NULL;
        memset(video, 0xa5, sizeof(video));
        assert(ReadBootVideo(video) == EFI_SUCCESS && !memcmp(video, empty, sizeof(video)));
        struct Probe missing = open_probe();
        assert(mark(&missing, U1) == CLOSED && mark(&missing, D2) == CLOSED);
    }
    assert(lookups == 7 && !blts);
    route = DIRECT;
    struct Probe probe = open_probe();
    assert(mark(&probe, 3) == CLOSED); // No loader-generated kernel milestone.
#define REJECT(field, bad) do { \
    __typeof__(field) orig = field; field = (bad); \
    assert(mark(&probe, U1) == UNAVAILABLE && !blts); field = orig; \
} while (0)
    REJECT(gop.Blt, NULL);
    REJECT(gop.Mode, NULL);
    REJECT(mode.MaxMode, 0);
    REJECT(mode.Mode, 1);
    REJECT(mode.Info, NULL);
    REJECT(mode.SizeOfInfo, sizeof(info)-1);
    REJECT(info.PixelFormat, PixelBltOnly);
    REJECT(info.PixelFormat, PixelRedGreenBlueReserved8BitPerColor);
    REJECT(info.PixelsPerScanLine, 639);
    REJECT(info.HorizontalResolution, X+W-1);
    REJECT(info.VerticalResolution, Y+H-1);
    REJECT(mode.FrameBufferSize, 4*672*480-1);
    REJECT(mode.FrameBufferBase, 0);
    REJECT(mode.FrameBufferBase, MAX_UINT64-3);
#undef REJECT
    fault = WRITE_FAIL;
    assert(mark(&probe, U1) == WRITE_ERROR && !mDirty && blts == 1);
    fault = READ_FAIL;
    assert(mark(&probe, U1) == READ_ERROR && blts == 3);
    fault = CORRUPT;
    assert(mark(&probe, D2) == MISMATCH && blts == 5);
    release();
    puts("Headless/serial-only, invalid modes, unsupported stage, write/read faults and mismatch OK");
}

static void stalled(void) {
    screen(640,480,640);
    route = DIRECT;
    struct Probe probe = open_probe();
    assert(mark(&probe, U1) == ECHO && mDirty && !submits); // no timer tick
    irq = FRAME_UNDERFLOW;
    O1GopRefresh(NULL, NULL);
    assert(mDirty && mConsecutiveFailures == 1);
    irq = 0;
    for (int i = 0; i < 3; ++i) O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 4 && delay_ms == 150 && submits == 4);
    irq = FRAME_CFG | FRAME_EOF;
#ifdef JINGHU_GOP_RECOVERY
    // Neither an old frame, a readback nor a rejected write buys a retry.
    Pixel pixel;
    assert(!O1GopBlt(&gop, &pixel, EfiBltVideoToBltBuffer, 0,0,0,0,1,1,0));
    assert(EFI_ERROR(O1GopBlt(&gop, &pixel, EfiBltVideoFill, 0,0,640,0,1,1,0)));
    for (int i = 0; i < 16; ++i) O1GopRefresh(NULL, NULL);
    assert(submits == 4 && mWriteSequence == mLastAttempt);
#endif
    assert(mark(&probe, D2) == ECHO);
    check_frame(D2);
    O1GopRefresh(NULL, NULL);
#ifdef JINGHU_GOP_RECOVERY
    assert(!mDirty && !mConsecutiveFailures && submits == 5);
    assert(mLastAttempt == 2 && mLastAttempt == mWriteSequence);
    O1GopRefresh(NULL, NULL);
    assert(submits == 6);
    puts("Recovered on fresh D2 only, normal refresh resumed");
#else
    assert(mDirty && mConsecutiveFailures == 4 && submits == 4);
    puts("Reproduced: readback OK, no fifth command-mode submit after four failures");
#endif
    release();
}

static void recovery(void) {
    screen(640,480,640);
    route = DIRECT;
    struct Probe probe = open_probe();
    assert(mark(&probe, U1) == ECHO);
    irq = FRAME_UNDERFLOW;
    for (int i = 0; i < 3; ++i) O1GopRefresh(NULL, NULL);
    assert(mDirty && mConsecutiveFailures == 3 && submits == 3);
    irq = FRAME_CFG | FRAME_EOF;
    O1GopRefresh(NULL, NULL);
    assert(!mDirty && !mConsecutiveFailures && submits == 4);
    assert(mark(&probe, D2) == ECHO);
    O1GopRefresh(NULL, NULL);
    assert(!mDirty && submits == 5);
    release();
    puts("Control: a successful fourth refresh resets the counter and allows a fifth");
}

#ifdef JINGHU_GOP_RECOVERY
// A software observation, not a display receipt. Superseded writes cannot
// borrow the completion of an earlier or later timer callback.
static int completed(UINT64 ticket) {
    return ticket && ticket == mWriteSequence && ticket == mLastAttempt &&
           !mBusy && !mDirty && !mConsecutiveFailures && !mTimerFailed && mCommandMode;
}

static void exhausted(void) {
    screen(640,480,640);
    struct Probe probe = open_probe();
    assert(mark(&probe, U1) == ECHO);
    for (int i = 0; i < 4; ++i) O1GopRefresh(NULL, NULL);
    assert(mark(&probe, D2) == ECHO);
    O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 5 && delay_ms == 250 && !completed(2));
    irq = FRAME_CFG | FRAME_EOF;
    for (int i = 0; i < 64; ++i) {
        assert(mark(&probe, U1) == WRITE_ERROR);
        O1GopRefresh(NULL, NULL);
    }
    assert(submits == 5 && delay_ms == 250 && mWriteSequence == 2);
    check_frame(D2);
    release();
    puts("Persistent timeout bounded to five attempts; later writes rejected");
}

static void replace_during_poll(void) {
    during_poll = NULL;
    assert(mBusy && !completed(1));
    struct Probe probe = open_probe();
    assert(mark(&probe, D2) == ECHO);
    O1GopRefresh(NULL, NULL); // nested callback must not submit
    assert(submits == 1);
}

static void attribution(void) {
    screen(640,480,640);
    struct Probe probe = open_probe();
    irq = FRAME_CFG | FRAME_EOF;
    assert(mark(&probe, U1) == ECHO && !completed(1)); // timer never dispatched
    during_poll = replace_during_poll;
    O1GopRefresh(NULL, NULL);
    assert(mDirty && !completed(1) && !completed(2));
    O1GopRefresh(NULL, NULL);
    assert(!completed(1) && completed(2));
    dispatch_on_restore = 1;
    assert(mark(&probe, U1) == ECHO && completed(3) && submits == 3);
    assert(mark(&probe, D2) == ECHO && !completed(3) && !completed(4));
    pending = FRAME_CFG | FRAME_EOF;
    stuck = 1;
    O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 1 && submits == 3 && !completed(4));
    stuck = 0;
    irq = FRAME_CFG; // old EOF should have been cleared
    O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 2 && !completed(4));
    irq = FRAME_EOF; // partial flags must not combine across attempts
    O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 3 && !completed(4));
    irq = FRAME_CFG | FRAME_EOF;
    O1GopRefresh(NULL, NULL);
    assert(completed(4) && !completed(3));
    mCommandMode = FALSE; // same stop condition as the exit callback
    O1GopRefresh(NULL, NULL);
    assert(!completed(4) && submits == 6);
    release();
    puts("Stale, missing, superseded and reentrant completions distinguished");
}

static EFI_STATUS create_status, timer_status;
static EFI_EVENT mRefreshEvent;
static unsigned timer_calls;
static EFI_STATUS EFIAPI create_event(UINT32 type, EFI_TPL tpl, EFI_EVENT_NOTIFY notify,
                                      VOID *context, EFI_EVENT *event) {
    assert(type == (EVT_TIMER | EVT_NOTIFY_SIGNAL) && tpl == TPL_CALLBACK);
    assert(notify == O1GopRefresh && !context);
    if (!EFI_ERROR(create_status)) *event = &services;
    return create_status;
}
static EFI_STATUS EFIAPI set_timer(EFI_EVENT event, EFI_TIMER_DELAY delay, UINT64 interval) {
    assert(event == &services && delay == TimerPeriodic && interval == 333333);
    ++timer_calls;
    return timer_status;
}
static void timer_setup(void) {
    services.CreateEvent = create_event;
    services.SetTimer = set_timer;
    for (int i = 0; i < 3; ++i) {
        screen(640,480,640);
        struct Probe probe = open_probe();
        timer_calls = 0;
        create_status = i == 0 ? EFI_OUT_OF_RESOURCES : EFI_SUCCESS;
        timer_status = i == 1 ? EFI_DEVICE_ERROR : EFI_SUCCESS;
#include "timer.inc"
        assert(timer_calls == (unsigned)(i != 0));
        assert(mark(&probe, U1) == (i == 2 ? ECHO : WRITE_ERROR));
        irq = FRAME_CFG | FRAME_EOF;
        O1GopRefresh(NULL, NULL);
        assert(completed(1) == (i == 2) && submits == (unsigned)(i == 2));
        release();
    }
    puts("Timer setup failure detectable; healthy timer still works");
}

static void unrelated_writes(void) {
    screen(640,480,640);
    struct Probe probe = open_probe();
    mCommandMode = FALSE;
    irq = FRAME_CFG | FRAME_EOF;
    assert(mark(&probe, U1) == ECHO);
    O1GopRefresh(NULL, NULL);
    assert(!submits && !completed(1));
    release();

    screen(640,480,640);
    probe = open_probe();
    irq = FRAME_CFG | FRAME_EOF | FRAME_UNDERFLOW;
    for (int i = 0; i < 5; ++i) {
        // An active console may draw between every tick. This must not
        // silently renew the budget, even when both success bits are set.
        assert(mark(&probe, i % 2 ? U1 : D2) == ECHO);
        O1GopRefresh(NULL, NULL);
        assert(!completed(mWriteSequence));
    }
    assert(submits == 5 && mConsecutiveFailures == 5);
    assert(mark(&probe, U1) == WRITE_ERROR);
    release();
    puts("Video mode unaffected; continuous drawing cannot reset an underflow streak");
}
#endif

int main(void) {
    services.RaiseTPL = raise_tpl;
    services.RestoreTPL = restore_tpl;
    services.HandleProtocol = handle;
    services.LocateProtocol = locate;
    gST->ConsoleOutHandle = &services;
    positive(3200,2136,3200,0);
    positive(2136,3200,2144,1);
    failures();
    recovery();
    stalled();
#ifdef JINGHU_GOP_RECOVERY
    exhausted();
    attribution();
    timer_setup();
    unrelated_writes();
#endif
    return 0;
}
