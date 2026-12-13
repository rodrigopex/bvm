#!/bin/sh
set -eu

source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
workspace="$source_dir/../ws"

if [ -e "$workspace" ] || [ -L "$workspace" ]; then
    printf '%s\n' "Refusing to overwrite existing workspace: $workspace" >&2
    exit 1
fi

export PYENV_VERSION=zephyr
west --version
mkdir "$workspace"
cd "$workspace"
mkdir manifest
cp "$source_dir/west.yml" manifest/west.yml
west init -l manifest
west update --narrow --fetch-opt=--depth=1

for checkout in zephyr modules/hal/cmsis_6; do
    shallow=$(git -C "$checkout" rev-parse --is-shallow-repository)
    count=$(git -C "$checkout" rev-list --count HEAD)
    if [ "$shallow" != true ] || [ "$count" != 1 ]; then
        printf '%s\n' "Expected a depth-one checkout: $checkout" >&2
        exit 1
    fi
done
west list -f '{name} {path} {revision}'
