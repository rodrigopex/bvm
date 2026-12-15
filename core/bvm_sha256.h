#ifndef BVM_SHA256_H
#define BVM_SHA256_H

#include <stddef.h>
#include <stdint.h>

/* Internal fixed-memory SHA-256 for the package interface fingerprint. */
struct bvm_sha256 {
    uint32_t digest[8];
    uint8_t block[64];
    size_t used;
    uint_least64_t bytes;
};

void bvm_sha256_init(struct bvm_sha256 *hash);
void bvm_sha256_update(struct bvm_sha256 *hash, const uint8_t *bytes, size_t size);
void bvm_sha256_finish(struct bvm_sha256 *hash, uint8_t digest[32]);

#endif
