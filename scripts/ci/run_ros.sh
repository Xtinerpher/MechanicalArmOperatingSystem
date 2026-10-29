#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
image=$(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' ci/ros-base-image.txt)
if [[ ! "$image" =~ ^ros:humble-ros-base-jammy@sha256:[0-9a-f]{64}$ ]]; then
  echo 'Pin ci/ros-base-image.txt before enabling ROS CI.' >&2
  exit 2
fi
mkdir -p artifacts/ros
# Docker's predefined proxy args stay out of the image; use the caller's network setup.
docker build --build-arg HTTP_PROXY --build-arg HTTPS_PROXY --build-arg NO_PROXY \
  --build-arg "ROS_BASE_IMAGE=$image" -f Dockerfile.ci -t arm-ros-ci . 2>&1 | tee artifacts/ros/container-build.log
# Dockerfile.ci caches the package XML schema; runtime checks need only local DDS.
docker run --rm --network none -e ROS_DOMAIN_ID=83 -e ROS_LOCALHOST_ONLY=1 \
  -v "$PWD/artifacts/ros:/artifacts" arm-ros-ci
