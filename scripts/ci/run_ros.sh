#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
image=$(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' ci/ros-base-image.txt)
if [[ ! "$image" =~ ^ros:humble-ros-base-jammy@sha256:[0-9a-f]{64}$ ]]; then
  echo 'Pin ci/ros-base-image.txt before enabling ROS CI.' >&2
  exit 2
fi
mkdir -p artifacts/ros
docker build --build-arg "ROS_BASE_IMAGE=$image" -f Dockerfile.ci -t arm-ros-ci . 2>&1 | tee artifacts/ros/container-build.log
# ament_xmllint retrieves the ROS package schema during colcon test.
# ROS_LOCALHOST_ONLY still keeps DDS traffic inside this container.
docker run --rm --network bridge -e ROS_DOMAIN_ID=83 -e ROS_LOCALHOST_ONLY=1 \
  -v "$PWD/artifacts/ros:/artifacts" arm-ros-ci
