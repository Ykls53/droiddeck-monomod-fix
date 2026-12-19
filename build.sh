#!/bin/sh
# 在 x86_64 Linux / WSL Ubuntu 里编译 LD_PRELOAD 影子库（需要 gcc、glibc 头）。
# 产物与技能里附带的 libsts2hide.so 一致（md5 bedfa41c7a304512617c31b3ca3a353b）。
set -e
cd "$(dirname "$0")"
gcc -shared -fPIC -O2 -o libsts2hide.so sts2hide.c -ldl
ls -l libsts2hide.so
md5sum libsts2hide.so