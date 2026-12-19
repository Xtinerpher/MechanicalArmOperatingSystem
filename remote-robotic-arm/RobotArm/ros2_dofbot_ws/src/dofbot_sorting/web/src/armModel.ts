import * as Three from "three";
import urdf from "../../../dofbot_moveit/urdf/dofbot.urdf?raw";

const vector = (value: string | null) =>
  new Three.Vector3(...(value ?? "0 0 0").split(/\s+/).map(Number));
const xml = new DOMParser().parseFromString(urdf, "application/xml");

export function createArm(scene: Three.Scene) {
  const root = new Three.Group();
  root.rotation.x = -Math.PI / 2;
  scene.add(root);

  const metal = new Three.MeshStandardMaterial({ color: 0xdde5e9, roughness: 0.55 });
  const accent = new Three.MeshStandardMaterial({ color: 0x357784, roughness: 0.48 });
  const dark = new Three.MeshStandardMaterial({ color: 0x293c48, roughness: 0.64 });
  const markerMaterial = new Three.MeshBasicMaterial({ color: 0x16718c, depthTest: false });

  function box(parent: Three.Object3D, dimensions: [number, number, number], surface = metal) {
    const mesh = new Three.Mesh(new Three.BoxGeometry(...dimensions), surface);
    parent.add(mesh);
    return mesh;
  }
  function shaft(parent: Three.Object3D, radius: number, length: number, surface = dark) {
    const mesh = new Three.Mesh(new Three.CylinderGeometry(radius, radius, length, 28), surface);
    mesh.rotation.x = Math.PI / 2;
    parent.add(mesh);
    return mesh;
  }

  box(root, [93, 88, 10], dark).position.z = 5;
  shaft(root, 33, 30, metal).position.z = 24;

  let previous: Three.Object3D = root;
  const axes: Three.Vector3[] = [];
  const joints = Array.from(xml.querySelectorAll("joint[type=revolute]")).map((joint, index) => {
    const fixed = new Three.Group();
    const origin = joint.querySelector("origin");
    fixed.position.copy(vector(origin?.getAttribute("xyz") ?? null)).multiplyScalar(1000);
    const rpy = vector(origin?.getAttribute("rpy") ?? null);
    fixed.rotation.set(rpy.x, rpy.y, rpy.z, "ZYX");
    previous.add(fixed);
    if (index > 0) {
      const length = fixed.position.length();
      const link = box(previous, [14, 19, length]);
      link.position.copy(fixed.position).multiplyScalar(0.5);
      link.quaternion.setFromUnitVectors(new Three.Vector3(0, 0, 1), fixed.position.clone().normalize());
      const strip = box(previous, [5, 20, length * 0.76], accent);
      strip.position.copy(link.position);
      strip.quaternion.copy(link.quaternion);
    }
    const turning = new Three.Group();
    fixed.add(turning);
    shaft(turning, index === 0 ? 26 : 12, 21, index === 0 ? accent : dark);
    axes.push(vector(joint.querySelector("axis")?.getAttribute("xyz") ?? null).normalize());
    previous = turning;
    return turning;
  });

  box(previous, [30, 25, 11], metal).position.z = 9;
  const fingers = [-1, 1].map(() => box(previous, [5, 11, 24], dark));
  const marker = new Three.Mesh(new Three.SphereGeometry(5, 18, 12), markerMaterial);
  marker.visible = false;
  marker.renderOrder = 2;
  root.add(marker);

  return {
    update(angles: number[], open: number, closed: number) {
      joints.forEach((joint, index) =>
        joint.quaternion.setFromAxisAngle(axes[index], Three.MathUtils.degToRad(angles[index] - 90)));
      const spread = open === closed ? 0.5 : Three.MathUtils.clamp((angles[5] - closed) / (open - closed), 0, 1);
      fingers.forEach((finger, index) =>
        finger.position.set((index === 0 ? -1 : 1) * (5 + 11 * spread), 0, 25));
    },
    target(point: { x: number; y: number; z: number } | null) {
      marker.visible = point !== null;
      if (point) marker.position.set(point.x, point.y, point.z);
    },
    dispose() {
      root.traverse((item) => {
        if (item instanceof Three.Mesh) item.geometry.dispose();
      });
      for (const material of [metal, accent, dark, markerMaterial]) material.dispose();
    },
  };
}
