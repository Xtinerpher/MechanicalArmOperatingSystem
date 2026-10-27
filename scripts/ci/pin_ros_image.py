"""Pin the Humble multi-platform image using the registry API; no Docker needed."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

TAG = 'humble-ros-base-jammy'


def resolve():
    with urllib.request.urlopen(
            'https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/ros:pull',
            timeout=30) as response:
        token = json.load(response)['token']
    request = urllib.request.Request(
        f'https://registry-1.docker.io/v2/library/ros/manifests/{TAG}',
        headers={'Authorization': 'Bearer ' + token,
                 'Accept': 'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read()
        digest = response.headers['Docker-Content-Digest']
    # Hash the exact bytes: parsing and reserializing the manifest changes its digest.
    if digest != 'sha256:' + hashlib.sha256(raw).hexdigest():
        raise ValueError('Registry digest did not match manifest content.')
    platforms = {(item.get('platform', {}).get('os'), item.get('platform', {}).get('architecture'))
                 for item in json.loads(raw)['manifests']}
    if not {('linux', 'amd64'), ('linux', 'arm64')}.issubset(platforms):
        raise ValueError('Expected Linux amd64 and arm64 images in the manifest.')
    return f'ros:{TAG}@{digest}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Print verified current digest without modifying the lock')
    args = parser.parse_args()
    image = resolve()
    if not args.check:
        target = Path(__file__).resolve().parents[2] / 'ci/ros-base-image.txt'
        target.write_text(image + '\n')
    print(image)


if __name__ == '__main__':
    main()
