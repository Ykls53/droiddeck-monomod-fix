#!/bin/sh
# 在 x86_64 Linux / WSL Ubuntu 里编译 LD_PRELOAD 影子库（需要 gcc、glibc 头）。
# 参考环境（WSL Ubuntu, GCC 15.2.0）编译产物 md5 为 bedfa41c7a304512617c31b3ca3a353b，见 prebuilt/；
# 换编译器/glibc/binutils 重编后 md5 变动属正常，功能等价核对方法见 README「注意」。
set -e
cd "$(dirname "$0")"
gcc -shared -fPIC -O2 -o libsts2hide.so sts2hide.c -ldl
ls -l libsts2hide.so
md5sum libsts2hide.so