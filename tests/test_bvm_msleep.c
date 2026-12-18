#include "bvm_vm.h"
#include "bvm_package_internal.h"
#include "bvm_sha256.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expr); exit(1); \
} } while (0)

static const uint8_t u32_pair[] = {BVM_LITERAL_U32, BVM_LITERAL_U32};
static const uint8_t i32_pair[] = {BVM_LITERAL_I32, BVM_LITERAL_I32};

struct fixture {
    uint8_t bytes[512];
    size_t size;
};

static void put16(uint8_t *p, uint16_t n)
{
    p[0] = (uint8_t)n;
    p[1] = (uint8_t)(n >> 8);
}

static void put32(uint8_t *p, uint32_t n)
{
    for (size_t i = 0; i < 4u; ++i) {
        p[i] = (uint8_t)(n >> (8u * i));
    }
}

/* Independent wire construction, not a frontend output or verifier helper.
 * The digest projection deliberately walks the wire records, with an external
 * Python hashlib golden below checking the v2 domain and exact projection. */
static void fingerprint(struct fixture *f, const struct bvm_msleep_config *sleep)
{
    struct bvm_sha256 hash;
    bvm_sha256_init(&hash);
    static const uint8_t v1[] = "BVM-IFACE-v1";
    static const uint8_t v2[] = "BVM-IFACE-v2";
    const uint8_t *domain = f->bytes[4] == 2u ? v2 : v1;
    bvm_sha256_update(&hash, domain, 13u);
    uint8_t prefix[7] = {0};
    memcpy(prefix + 1, f->bytes + 14, 4u);
    memcpy(prefix + 5, f->bytes + 6, 2u);
    bvm_sha256_update(&hash, prefix, sizeof(prefix));
    uint8_t entry[9];
    memcpy(entry, f->bytes + 50, 4u);
    memcpy(entry + 4, f->bytes + 60, 5u);
    bvm_sha256_update(&hash, entry, sizeof(entry));
    bvm_sha256_update(&hash, f->bytes + 10, 2u);
    const size_t imports = (size_t)f->bytes[10] * 9u;
    bvm_sha256_update(&hash, f->bytes + 65, imports);
    if (f->bytes[4] == 2u) {
        uint8_t limits[12];
        put32(limits, sleep->sleep_native_id);
        put32(limits + 4, sleep->max_call_ms);
        put32(limits + 8, sleep->max_invocation_ms);
        bvm_sha256_update(&hash, limits, sizeof(limits));
    }
    bvm_sha256_finish(&hash, f->bytes + 18);
}

static struct fixture make_fixture(uint8_t version, uint32_t entry_id, uint8_t profile,
                                    const struct bvm_native_authority *imports, uint8_t count,
                                    const uint8_t *code, uint16_t length, uint16_t peak,
                                    uint16_t fuel, const struct bvm_msleep_config *sleep)
{
    struct fixture f = {{0}, 65u + (size_t)count * 9u + length};
    CHECK(f.size <= sizeof(f.bytes));
    memcpy(f.bytes, "BVMP", 4u);
    f.bytes[4] = version;
    put16(f.bytes + 6, 1u);
    put16(f.bytes + 10, count);
    put16(f.bytes + 12, length);
    put32(f.bytes + 14, 9200u);
    put32(f.bytes + 50, entry_id);
    put16(f.bytes + 54, length);
    put16(f.bytes + 56, peak);
    put16(f.bytes + 58, fuel);
    f.bytes[60] = profile;
    f.bytes[61] = 1u;
    f.bytes[62] = 1u;
    memcpy(f.bytes + 63, u32_pair, 2u);
    for (size_t i = 0; i < count; ++i) {
        uint8_t *p = f.bytes + 65u + 9u * i;
        put32(p, imports[i].id);
        p[4] = imports[i].effects;
        p[5] = 1u;
        p[6] = 1u;
        memcpy(p + 7, i32_pair, 2u);
    }
    memcpy(f.bytes + 65u + (size_t)count * 9u, code, length);
    fingerprint(&f, sleep);
    return f;
}

struct machine {
    struct bvm_vm vm;
    struct bvm_msleep_config sleep;
    struct bvm_native_authority natives[3];
    uint32_t stack[4];
    uint32_t data[1];
    const struct bvm_native_authority *bindings[2][3];
    uint8_t scratch[2048];
    struct bvm_vm_config config;
};

static struct bvm_vm *reenter;
static const struct bvm_behavior_image *reenter_image;
static unsigned int effects;

/* Test binding only: no OS sleep or target qualification is claimed. */
static int sleep_stub(struct bvm_native_stack *stack, void *user)
{
    const struct bvm_msleep_config *sleep = user;
    uint32_t cell;
    if (!bvm_native_pop(stack, &cell)) {
        return -1;
    }
    const int32_t duration = bvm_cell_as_i32(cell);
    if (duration < 0 || (uint32_t)duration > sleep->max_call_ms) {
        return -1;
    }
    ++effects;
    if (reenter != NULL) {
        uint32_t output;
        CHECK(bvm_vm_run(reenter, BVM_CALL_THREAD) == BVM_ERR_BUSY);
        CHECK(bvm_vm_push_u32(reenter, 99u) == BVM_ERR_BUSY);
        CHECK(bvm_vm_pop_u32(reenter, &output) == BVM_ERR_BUSY);
        CHECK(bvm_vm_load(reenter, reenter_image).status == BVM_ERR_BUSY);
        CHECK(bvm_vm_init(reenter, NULL, NULL).status == BVM_ERR_BUSY);
        CHECK(bvm_vm_deinit(reenter) == BVM_ERR_BUSY);
    }
    return bvm_native_push(stack, 0u) ? 1 : -1;
}

static void prepare(struct machine *m)
{
    memset(m, 0, sizeof(*m));
    m->sleep = (struct bvm_msleep_config){BVM_MSLEEP_NATIVE_ID, 1000u, 3000u};
    m->natives[0] = (struct bvm_native_authority){
        2u, BVM_NATIVE_NONBLOCKING, {1u, 1u, i32_pair}, sleep_stub, &m->sleep};
    m->natives[1] = (struct bvm_native_authority){
        3u, BVM_NATIVE_MAY_BLOCK, {1u, 1u, i32_pair}, sleep_stub, &m->sleep};
    m->natives[2] = (struct bvm_native_authority){
        BVM_MSLEEP_NATIVE_ID, BVM_NATIVE_MAY_BLOCK, {1u, 1u, i32_pair},
        sleep_stub, &m->sleep};
    m->config = (struct bvm_vm_config){
        .interface_id = 9200u, .signature = {1u, 1u, u32_pair},
        .natives = m->natives, .native_count = 3u, .fuel_ceiling = 100u,
        .package_limit = 512u, .stack = m->stack, .stack_capacity = 4u,
        .data = m->data, .data_capacity = 1u,
        .bindings = {m->bindings[0], m->bindings[1]}, .binding_capacity = 3u,
        .scratch = m->scratch, .scratch_size = sizeof(m->scratch), .msleep = &m->sleep,
    };
}

static enum bvm_package_admission verify(struct machine *m, struct fixture *f)
{
    const struct bvm_package_authority a = {
        .interface_id = 9200u, .natives = m->config.natives,
        .native_count = m->config.native_count, .package_limit = m->config.package_limit,
    };
    const struct bvm_package_storage storage = {
        m->stack, m->config.stack_capacity, m->data, m->config.data_capacity,
        m->bindings[0], m->config.binding_capacity,
    };
    struct bvm_verified_package out;
    const enum bvm_package_admission result = bvm_package_verify_machine_msleep(
        &out, f->bytes, f->size, &a, &storage, m->scratch, m->config.scratch_size,
        m->config.fuel_ceiling, m->config.signature, m->config.msleep);
    CHECK(result == BVM_PACKAGE_ACCEPT || out.private_verified == NULL);
    return result;
}

static struct fixture calls(struct machine *m, unsigned int count, uint32_t duration)
{
    uint8_t code[64];
    size_t pos = 0u;
    CHECK(count <= 6u);
    for (unsigned int i = 0; i < count; ++i) {
        code[pos++] = BVM_OP_PUSH;
        code[pos++] = BVM_LITERAL_I32;
        put32(code + pos, duration);
        pos += 4u;
        code[pos++] = BVM_OP_NATIVE;
        put16(code + pos, 0u);
        pos += 2u;
        code[pos++] = BVM_OP_DROP;
    }
    code[pos++] = BVM_OP_HALT;
    return make_fixture(2u, 1u, BVM_PROFILE_THREAD, &m->natives[2], 1u,
                        code, (uint16_t)pos, count != 0u ? 2u : 1u,
                        (uint16_t)(3u * count + 1u), &m->sleep);
}

static void admission(void)
{
    struct machine m;
    prepare(&m);
    const uint8_t halt[] = {BVM_OP_HALT};
    struct fixture echo = make_fixture(2u, 1u, 0u, NULL, 0u, halt, 1u, 1u, 1u, &m.sleep);
    static const uint8_t golden[] = {
        0x61,0xbb,0x11,0xcf,0x90,0xcc,0x1a,0xb8,0xd8,0x18,0x01,0xd6,0x9d,0x59,0x5b,0xee,
        0x80,0x09,0x85,0x7d,0x2c,0xd8,0x88,0x05,0xa8,0x75,0xfc,0x2d,0x00,0x68,0x6e,0x37,
    };
    CHECK(memcmp(echo.bytes + 18, golden, sizeof(golden)) == 0);
    CHECK(verify(&m, &echo) == BVM_PACKAGE_ACCEPT);
    struct fixture f = calls(&m, 3u, 1u);
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT);
    m.config.scratch_size = 124u; /* original quota: 2*31 + 10*(4+2) + 2 */
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT);
    m.config.scratch_size = 123u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_VERIFY_SCRATCH);
    m.config.scratch_size = sizeof(m.scratch);
    f = calls(&m, 4u, 1u);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
    /* Decode, capacity, CFG, interface and format all precede reservation. */
    f.bytes[f.size - 1u] = 0xff;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CODE);
    f = calls(&m, 4u, 1u);
    f.bytes[f.size - 1u] = BVM_OP_DROP;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONTROL_FLOW);
    f.bytes[18] ^= 1u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_INTERFACE);
    f.bytes[69] = 3u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_FORMAT);
    f = calls(&m, 4u, 1u);
    m.config.scratch_size = 0u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_VERIFY_SCRATCH);
    m.config.scratch_size = sizeof(m.scratch);
    m.config.stack_capacity = 1u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_STACK_CAPACITY);
    m.config.stack_capacity = 4u;
    f.bytes[63] = BVM_LITERAL_I32;
    CHECK(verify(&m, &f) == BVM_PACKAGE_INTERFACE);
    f = echo;
    f.bytes[50] = 2u;
    fingerprint(&f, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
    f = echo;
    f.bytes[60] = BVM_PROFILE_INLINE;
    fingerprint(&f, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
    f = make_fixture(2u, 1u, 0u, m.natives, 3u, halt, 1u, 1u, 1u, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE); /* unused other MAY_BLOCK */
    struct bvm_native_authority mixed[] = {m.natives[0], m.natives[2]};
    f = make_fixture(2u, 1u, 0u, mixed, 2u, halt, 1u, 1u, 1u, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT);
    f.bytes[78] = BVM_NATIVE_INLINE_SAFE; /* forge the sleep import's effect */
    fingerprint(&f, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_INTERFACE);
    f = calls(&m, 0u, 0u); /* unused sleep import reserves zero */
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT);
    m.sleep.max_invocation_ms = 1000u;
    CHECK(verify(&m, &echo) == BVM_PACKAGE_INTERFACE); /* even without import */
    fingerprint(&echo, &m.sleep);
    CHECK(verify(&m, &echo) == BVM_PACKAGE_ACCEPT);
    m.config.msleep = NULL;
    CHECK(verify(&m, &echo) == BVM_PACKAGE_VERSION);
    echo.bytes[4] = 1u;
    echo.bytes[50] = 7u; /* v1 ID remains unrestricted */
    fingerprint(&echo, NULL);
    CHECK(verify(&m, &echo) == BVM_PACKAGE_ACCEPT);
    m.config.msleep = &m.sleep;
    CHECK(verify(&m, &echo) == BVM_PACKAGE_ACCEPT);
    f = calls(&m, 0u, 0u);
    f.bytes[4] = 1u;
    fingerprint(&f, NULL);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
    m.config.msleep = NULL;
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
    /* General API must refuse v2 even with otherwise valid authority. */
    const struct bvm_entry_authority entry = {1u, 0u, 100u, {1u, 1u, u32_pair}};
    const struct bvm_package_authority a = {
        .interface_id = 9200u, .entries = &entry, .entry_count = 1u, .package_limit = 512u,
    };
    const struct bvm_package_storage s = {.stack = m.stack, .stack_capacity = 4u};
    struct bvm_verified_package out;
    echo.bytes[4] = 2u;
    CHECK(bvm_package_verify(&out, echo.bytes, echo.size, &a, &s,
                             m.scratch, sizeof(m.scratch)) == BVM_PACKAGE_VERSION);
}

static void conservative_branches(void)
{
    struct machine m;
    prepare(&m);
    m.sleep.max_invocation_ms = 1000u;
    const uint8_t code[] = {
        BVM_OP_PUSH, BVM_LITERAL_BOOL, 1,0,0,0, BVM_OP_JZ, 22,0,
        BVM_OP_PUSH, BVM_LITERAL_I32, 1,0,0,0, BVM_OP_NATIVE, 0,0, BVM_OP_DROP,
        BVM_OP_JMP, 32,0,
        BVM_OP_PUSH, BVM_LITERAL_I32, 1,0,0,0, BVM_OP_NATIVE, 0,0, BVM_OP_DROP,
        BVM_OP_HALT,
    };
    struct fixture f = make_fixture(2u, 1u, 0u, &m.natives[2], 1u,
                                     code, sizeof(code), 2u, 7u, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
    m.sleep.max_invocation_ms = 2000u;
    fingerprint(&f, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT);
    m.sleep.max_call_ms = INT32_MAX;
    m.sleep.max_invocation_ms = UINT32_MAX;
    f = calls(&m, 2u, 0u);
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT);
    f = calls(&m, 3u, 0u);
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
}

static void mixed_reservation(void)
{
    struct machine m;
    prepare(&m);
    m.sleep.max_invocation_ms = 1000u;
    struct bvm_native_authority imports[] = {m.natives[0], m.natives[2]};
    const uint8_t code[] = {
        BVM_OP_PUSH, BVM_LITERAL_I32, 1,0,0,0, BVM_OP_NATIVE, 0,0, BVM_OP_DROP,
        BVM_OP_PUSH, BVM_LITERAL_I32, 1,0,0,0, BVM_OP_NATIVE, 1,0, BVM_OP_DROP,
        BVM_OP_HALT,
    };
    struct fixture f = make_fixture(2u, 1u, 0u, imports, 2u,
                                     code, sizeof(code), 2u, 7u, &m.sleep);
    CHECK(verify(&m, &f) == BVM_PACKAGE_ACCEPT); /* only ordinal 1 charges */
    f.bytes[65u + 18u + 7u] = 1u; /* first NATIVE now also selects sleep */
    CHECK(verify(&m, &f) == BVM_PACKAGE_PROFILE);
}

static void configuration(void)
{
    struct machine m;
    prepare(&m);
    struct fixture f = calls(&m, 1u, 1u);
    m.sleep.max_call_ms = 0u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    CHECK(bvm_vm_init(&m.vm, &m.config, NULL).status == BVM_ERR_ARGUMENT);
    CHECK(m.vm.private_self == NULL);
    m.sleep.max_call_ms = (uint32_t)INT32_MAX + 1u;
    m.sleep.max_invocation_ms = UINT32_MAX; /* isolate the L ceiling */
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    CHECK(bvm_vm_init(&m.vm, &m.config, NULL).status == BVM_ERR_ARGUMENT);
    CHECK(m.vm.private_self == NULL);
    m.sleep.max_call_ms = 1000u;
    m.sleep.max_invocation_ms = 999u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    m.sleep.max_invocation_ms = 3000u;
    ++m.sleep.sleep_native_id;
    ++m.natives[2].id; /* matching binding remains present and sorted */
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    CHECK(bvm_vm_init(&m.vm, &m.config, NULL).status == BVM_ERR_ARGUMENT);
    CHECK(m.vm.private_self == NULL);
    --m.sleep.sleep_native_id;
    --m.natives[2].id;
    m.natives[2].user = NULL;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    struct bvm_msleep_config other = m.sleep;
    m.natives[2].user = &other;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    m.natives[2].user = &m.sleep;
    m.natives[2].effects = BVM_NATIVE_NONBLOCKING;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    m.natives[2].effects = BVM_NATIVE_MAY_BLOCK;
    m.natives[2].signature.types = u32_pair;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    m.natives[2].signature.types = i32_pair;
    m.natives[2].call = NULL;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    prepare(&m);
    m.config.signature = (struct bvm_signature){1u, 1u, i32_pair};
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    prepare(&m);
    m.config.native_count = 2u;
    CHECK(verify(&m, &f) == BVM_PACKAGE_CONFIGURATION);
    prepare(&m);
    m.config.scratch = (uint8_t *)&m.sleep;
    m.config.scratch_size = sizeof(m.sleep);
    CHECK(bvm_vm_init(&m.vm, &m.config, NULL).status == BVM_ERR_ARGUMENT);
    CHECK(m.vm.private_self == NULL);
}

static void persistent_replacement(void)
{
    struct machine m;
    prepare(&m);
    const uint8_t code[] = {BVM_OP_STORE, 0,0, BVM_OP_LOAD, 0,0, BVM_OP_HALT};
    struct fixture stateful = make_fixture(2u, 1u, 0u, NULL, 0u, code,
                                            sizeof(code), 1u, 3u, &m.sleep);
    /* Insert one persistent slot; slots/code are outside the fingerprint. */
    memmove(stateful.bytes + 70, stateful.bytes + 65, sizeof(code));
    put16(stateful.bytes + 8, 1u);
    stateful.bytes[65] = BVM_LITERAL_U32;
    put32(stateful.bytes + 66, 7u);
    stateful.size += 5u;
    struct fixture rejected = calls(&m, 4u, 1u);
    const struct bvm_behavior_image bad = {rejected.bytes, rejected.size};
    const struct bvm_behavior_image image = {stateful.bytes, stateful.size};
    CHECK(bvm_vm_init(&m.vm, &m.config, &image).status == BVM_OK);
    CHECK(m.data[0] == 7u);
    CHECK(bvm_vm_push_u32(&m.vm, 88u) == BVM_OK);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(m.data[0] == 88u);
    CHECK(bvm_vm_load(&m.vm, &bad).admission == BVM_PACKAGE_PROFILE);
    CHECK(m.data[0] == 88u);
    uint32_t output;
    CHECK(bvm_vm_pop_u32(&m.vm, &output) == BVM_OK && output == 88u);
    CHECK(bvm_vm_push_u32(&m.vm, 99u) == BVM_OK);
    CHECK(bvm_vm_load(&m.vm, &bad).admission == BVM_PACKAGE_PROFILE);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(m.data[0] == 99u);
    struct fixture replacement = stateful; /* disjoint backing for success */
    const struct bvm_behavior_image next = {replacement.bytes, replacement.size};
    CHECK(bvm_vm_load(&m.vm, &next).status == BVM_OK);
    CHECK(m.data[0] == 7u);
    CHECK(bvm_vm_pop_u32(&m.vm, &output) == BVM_ERR_NO_RESULT);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_ERR_INPUT_COUNT);
    CHECK(bvm_vm_deinit(&m.vm) == BVM_OK);
}

static void lifecycle(void)
{
    struct machine m;
    prepare(&m);
    struct fixture good = calls(&m, 3u, 0u);
    struct fixture bad = calls(&m, 4u, 1u);
    struct bvm_behavior_image image = {good.bytes, good.size};
    const struct bvm_behavior_image rejected = {bad.bytes, bad.size};
    CHECK(bvm_vm_init(&m.vm, &m.config, &rejected).status == BVM_ERR_ADMISSION);
    CHECK(bvm_vm_push_u32(&m.vm, 1u) == BVM_ERR_NO_PROGRAM);
    CHECK(bvm_vm_load(&m.vm, &image).status == BVM_OK);
    CHECK(bvm_vm_push_u32(&m.vm, 42u) == BVM_OK);
    CHECK(bvm_vm_load(&m.vm, &rejected).admission == BVM_PACKAGE_PROFILE);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_OTHER) == BVM_ERR_CONTEXT);
    reenter = &m.vm;
    reenter_image = &rejected;
    effects = 0u;
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(effects == 3u);
    reenter = NULL;
    CHECK(bvm_vm_load(&m.vm, &rejected).status == BVM_ERR_ADMISSION);
    uint32_t output = 0u;
    CHECK(bvm_vm_pop_u32(&m.vm, &output) == BVM_OK && output == 42u);
    CHECK(bvm_vm_push_u32(&m.vm, 43u) == BVM_OK);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(effects == 6u);
    struct fixture fault = calls(&m, 1u, UINT32_MAX);
    image = (struct bvm_behavior_image){fault.bytes, fault.size};
    CHECK(bvm_vm_load(&m.vm, &image).status == BVM_OK);
    CHECK(bvm_vm_pop_u32(&m.vm, &output) == BVM_ERR_NO_RESULT);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_ERR_INPUT_COUNT);
    CHECK(bvm_vm_push_u32(&m.vm, 44u) == BVM_OK);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_ERR_NATIVE_FAULT);
    CHECK(effects == 6u);
    CHECK(bvm_vm_pop_u32(&m.vm, &output) == BVM_ERR_NO_RESULT);
    struct fixture excessive = calls(&m, 1u, 1001u);
    image = (struct bvm_behavior_image){excessive.bytes, excessive.size};
    CHECK(bvm_vm_load(&m.vm, &image).status == BVM_OK);
    CHECK(bvm_vm_push_u32(&m.vm, 45u) == BVM_OK);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_ERR_NATIVE_FAULT);
    CHECK(effects == 6u);
    image = (struct bvm_behavior_image){good.bytes, good.size};
    CHECK(bvm_vm_load(&m.vm, &image).status == BVM_OK);
    CHECK(bvm_vm_push_u32(&m.vm, 46u) == BVM_OK);
    CHECK(bvm_vm_run(&m.vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(bvm_vm_pop_u32(&m.vm, &output) == BVM_OK && output == 46u);
    CHECK(bvm_vm_deinit(&m.vm) == BVM_OK);
    CHECK(bvm_vm_init(&m.vm, &m.config, NULL).status == BVM_OK);
    CHECK(bvm_vm_load(&m.vm, &image).status == BVM_OK);
    CHECK(bvm_vm_deinit(&m.vm) == BVM_OK);
}

int main(void)
{
    admission();
    conservative_branches();
    mixed_reservation();
    configuration();
    persistent_replacement();
    lifecycle();
    puts("msleep admission and host-stub lifecycle passed");
    return 0;
}
