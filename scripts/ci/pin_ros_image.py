"""Resolve a real multi-platform image digest; network/Docker access is required."""
import argparse
import json
import re
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--image', default='ros:humble-ros-base-jammy')
args = parser.parse_args()
if '@' in args.image or any(c.isspace() for c in args.image):
    parser.error('Pass an image tag, not a digest or whitespace.')
raw = subprocess.check_output(['docker', 'buildx', 'imagetools', 'inspect', args.image,
                               '--format', '{{json .Manifest}}'])
digest = json.loads(raw)['digest']
if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
    raise SystemExit('Registry returned an invalid digest.')
target = Path(__file__).resolve().parents[2] / 'ci/ros-base-image.txt'
target.write_text(f'{args.image}@{digest}\n')
print(target.read_text(), end='')
