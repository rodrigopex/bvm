#include "bvm_behavior_hello.h"
#include "hello_native.h"

#include <zephyr/sys/printk.h>

int hello_native(struct bvm_native_stack *frame, void *user)
{
    (void)frame;
    (void)user;
    printk("Hello, world!\n");
    return 0;
}

int main(void)
{
    return bvm_exec_inst(&bvm_behavior_hello, BVM_CALL_THREAD) == BVM_OK ? 0 : 1;
}
