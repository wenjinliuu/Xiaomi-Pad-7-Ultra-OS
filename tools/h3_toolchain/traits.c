// Compile-only assertions for the patched Clang, in both C and C++.
#ifndef __cplusplus
#define static_assert _Static_assert
#endif
#if !__has_builtin(__builtin_xnu_type_summary) || \
    !__has_builtin(__builtin_xnu_type_signature) || \
    !__has_builtin(__builtin_xnu_types_compatible)
#error XNU type traits unavailable
#endif

struct Pair { void *p; unsigned long data; };
struct Same { int *p; long data; };
struct Reversed { long data; int *p; };
static_assert(sizeof(struct Pair) == 16, "64-bit layout");
static_assert(__builtin_xnu_type_summary(struct Pair) == 6, "pointer and data");
static_assert(__builtin_xnu_types_compatible(struct Pair, struct Same), "same granules");
static_assert(!__builtin_xnu_types_compatible(struct Pair, struct Reversed), "different order");
static_assert(__builtin_strcmp(__builtin_xnu_type_signature(struct Pair), "12") == 0,
              "pointer followed by data");

int start(void) { return __builtin_xnu_type_summary(struct Pair); }
