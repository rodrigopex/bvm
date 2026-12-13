; Return [incremented count, count >= 3]. Native IDs are local to the sample.
LOAD 0
PUSH u32 1
NATIVE 0
STORE 0
LOAD 0
LOAD 0
PUSH u32 3
NATIVE 1
JZ reached
PUSH bool false
JMP done
reached:
PUSH bool true
done:
HALT
