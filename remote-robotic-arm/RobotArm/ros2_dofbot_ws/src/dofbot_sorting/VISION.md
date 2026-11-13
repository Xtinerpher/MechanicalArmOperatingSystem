# Vision scan and planar localization (#8)

The vision service captures a fresh frame per request and saves PNG evidence and
`scan.json`. It returns pixels; `Localizer` is consumed by the integrated batch coordinator. It never drives the arm. The caller must confirm the calibrated
observing pose by readback before **each** scan. Running this node does not verify
that precondition. Do not run `sorting_substitute` in the same namespace.

## Use

After building and sourcing Humble, with a measured configuration and a model
that meets the contract below:

```bash
ros2 run dofbot_sorting sorting_vision --config /data/site-calibration.json \
  --model /data/yolov5s.om --image-root /data/scans --camera 0
# Only after observing-pose readback is confirmed by the caller:
ros2 service call /sorting/scan dofbot_info/srv/Scan \
  '{batch_id: batch-1, scan_id: scan-unique-1}'
```

A no-camera single-image check uses the identical processing path:

```bash
ros2 run dofbot_sorting sorting_vision_check --config /data/site-calibration.json \
  --model /data/yolov5s.om --input /data/fixed.png \
  --image-root /tmp/vision-check --batch-id single-image --scan-id check-unique-1
```

For software-only testing, replace `--model` with `--predictions` pointing to a
NumPy `.npy` fixture with shape `[1,N,9]`. Use `config/vision.synthetic.json`
only for synthetic tests; the camera node rejects it. Live camera profiles also require verified=true. The integrated coordinator checks the exact vision digest and corresponding motion profile; see the repository integration guide. No checkpoint, `.om` or
runtime download occurs in CI. A single-image check neither confirms physical
pose nor starts sorting.

## Frozen software model contract

- Four classes in this order: `red, green, blue, yellow`. No COCO label mapping.
- Input: one BGR uint8 raw image of the configured resolution. Warp with
  `raw_to_image` into the named calibration image space and `image_size`, using
  OpenCV bilinear interpolation and constant black borders. No implicit lens
  correction: calibration must account for the actual camera setup.
- Letterbox: bilinear resize to rounded integer dimensions, centered padding
  filled with 114 (odd extra pixel on right/bottom), BGR→RGB, float32 /255,
  contiguous `[1,3,H,W]`. Inverse boxes use the actual horizontal/vertical
  resize ratios and integer padding.
- Output: one float32 tensor `[1,N,9]`, each row
  `[cx,cy,w,h,objectness,p_red,p_green,p_blue,p_yellow]`. Coordinates are in
  model pixels; probabilities in `[0,1]`. This is the decoded YOLOv5 prediction
  tensor, **before NMS**, not logits, feature maps or a fused-NMS export.
- Score is objectness × highest class probability. Deterministic class-aware
  greedy NMS, confidence descending then original row order; IoU greater than
  the configured threshold is suppressed. Candidate retention and NMS thresholds
  are explicit configuration; the coordinator's task threshold is separate.
- Restore boxes to calibration pixels and round to nearest integer without
  clipping. `Localizer` rejects each out-of-image candidate separately; other
  reliable targets remain available. Clipping the coordinates would shift the
  center and create a misleading grab point. Only drawing is clipped to the
  image. Right/bottom are exclusive. Invalid shape, dtype,
  probabilities, non-finite output, zero area or coordinates unrepresentable by
  ROS int64 are inference errors, never empty success.
  `[1,0,9]` is a valid empty prediction tensor. An all-low tensor is also empty.

The `.om` adapter loads `ais_bench.infer.interface.InferSession` lazily. It requires
one static FP16 NCHW input and one FP16 `[1,N,9]` output, verifies the runtime
descriptors and actual output, and rejects incompatible models. The application
still supplies FP32 tensors: only this adapter converts input to contiguous FP16
and promotes output to FP32 before parsing. Promotion preserves FP16 rounding;
it does not recover precision. The model SHA identifies the exact OM bytes.

Atlas currently has `ais-bench`/`aclruntime` 0.0.2. Its `finalize()` releases the
native model and ACL context; it has no `free_resource()`. Use the adapter as a
context manager or call `close()` exactly when its work is finished (repeated
close is safe). Cleanup errors cannot replace an existing failure. The CLI closes
before returning success, and the ROS entry shuts down ROS even if SDK cleanup
fails. The adapter owns its session; sharing an SDK session with another component
is unsupported. Camera/runtime imports and device access happen only on the real
executable path.

The current model at `/home/fourth180_atlas_om_20261030/output/fourth180_bs1.om`
matches these native shapes and types and uses the four configured colors, with
boxes for the colored top face. Six existing fixed images have been compared
against ONNX using byte-identical quantized input; see the November record below.
Those diagnostics used the existing model script. The user-approved trial bounds
for those six images require matching candidate counts/colors/pairs, at most one
original-image pixel per integer box coordinate and score difference at most
0.003, at thresholds 0.1/0.25 with NMS IoU 0.45. The saved comparison meets them;
raw tensor differences remain separately recorded. Running this repository's
adapter in an exact Atlas candidate remains pending. CI continues to use a
substitute SDK and downloads no model.

## Calibration and evidence

`vision.synthetic.json` documents the required JSON shape with invented geometry.
Copy and replace **all** site data; `kind=measured` is a human declaration, not
proof of calibration. Record device/camera, observing joint angles (servo degrees),
resolution, version and applicability. Device, mount, pose or resolution changes
invalidate the calibration. Assign a new `image_space` whenever its geometry or
calibration changes; the coordinator must compare that exact identity. `raw_to_image` and `pixel_to_base` must be finite,
invertible 3×3 homographies. Base mapping is planar; x/y are multiplied by
`unit_scale_to_mm`, z is explicitly `z_mm`. The workspace bounds are in mm.
Bounds and height must come from measurements; they do not prove IK feasibility.

`CalibrationError` denotes global invalid configuration/space mismatch and must
block the batch. `LocalizationError` denotes a bad individual box/point (including
an invalid perspective denominator or a point outside the workspace). The coordinator catches the former first; no point is returned on either error.

Each globally unique `scan_id` reserves its own directory. Reuse is rejected
without taking a new picture or overwriting evidence, including across batches
and process restarts. IDs allow ASCII letters/digits plus `-_.`, starting with
an alphanumeric, up to 128 characters. `FileImageStore.read(scan_id, kind)` returns
`scan_id`, `kind`, `media_type=image/png`, `image_bytes`, or raises an explicit
missing error. It never falls back to another scan. HTTP/SQLite associations are connected through the coordinator and evidence validator; the image-store interface remains the file boundary.

Original PNG is saved before inference. Annotated PNG is drawn in calibration
space; even an empty detection has an annotated image. Failures retain completed
references and explain missing evidence. Capture and inference failures have
separate statuses. Any image/metadata write failure returns `IMAGE_SAVE_ERROR`,
preserving earlier failure reasons; no non-OK result supplies usable candidates.
Disk faults can leave an incomplete reserved directory; do not reuse its ID.
No cross-filesystem/database transaction is claimed.

`scan.json` includes batch/scan/candidate ids, status/reason, UTC timestamp,
model/config/calibration identity, both image spaces/sizes, tensor contract,
letterbox geometry and phase timings. The persisted `total` excludes its own
metadata write; the CLI response and ROS log include `metadata_save` and the full
`total`. A metadata-write failure is reported
in the service response; a broken disk may prevent saving that response itself.
The model version is its SHA-256; configuration SHA-256 covers the exact file.
The `input`/`output` entries describe application FP32 arrays, not native OM
buffers. Fixed-image diagnostics separately record native FP16 shape, dtype and
SHA-256. Record driver/CANN/runtime/ATC/export versions separately in Atlas evidence.

## Dependencies and acceptance

ROS dependencies are declared through rosdep (`python3-numpy`, `python3-opencv`).
For an isolated non-ROS test environment, use NumPy 1.26.4, OpenCV headless
4.10.0.84 and pytest 8.3.5. Install the site-compatible `ais_bench`/`aclruntime`
and camera support separately on Atlas; no speculative runtime version is pinned.

See the repository's `docs/test-records/2026-11-01-8-om-adapter.md` for the current
software and fixed-image evidence; the October record describes the earlier draft.
Measured calibration, confirmed-pose capture, exact-candidate Atlas checks and
broader model parity/timing acceptance remain pending. Passing fixture tests or
diagnostics does not close #8 or pass G2.
