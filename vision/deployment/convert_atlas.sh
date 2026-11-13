#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ -f output/fourth180_bs1.om ]]; then
    echo 'output/fourth180_bs1.om exists; use the existing model or a new deployment directory.' >&2
    exit 2
fi
if ! command -v atc >/dev/null 2>&1; then
    echo 'ATC is not in PATH. Load the existing CANN environment first.' >&2
    exit 2
fi
soc="$(python -c 'import acl; print(acl.get_soc_name())')"
if [[ ! "$soc" =~ ^Ascend310(B|P)[A-Za-z0-9]*$ ]]; then
    echo "Unexpected SoC reported by acl: $soc" >&2
    exit 2
fi
mkdir -p output
printf 'Converting fourth-round model for %s\n' "$soc"
atc --model=fourth180.onnx \
    --framework=5 \
    --output=output/fourth180_bs1 \
    --input_format=NCHW \
    --input_shape='images:1,3,640,640' \
    --soc_version="$soc" \
    --input_fp16_nodes=images \
    --output_type=FP16 \
    --log=error 2>&1 | tee output/conversion.log
test -s output/fourth180_bs1.om
printf 'Conversion completed: output/fourth180_bs1.om\n'
