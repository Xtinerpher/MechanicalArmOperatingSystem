from .garbage_grap import validate_joints


class GarbageIdentify:
    def __init__(self, detector, coordinates, kinematics=None, sorter=None):
        self.detector = detector
        self.coordinates = coordinates
        self.kinematics = kinematics
        self.sorter = sorter
        self.last_detections = []

    def get_pos(self, image):
        self.last_detections = self.detector.detect(image)
        selected = {}
        for detection in self.last_detections:
            try:
                position = self.coordinates.bbox_to_base(detection.bbox_px)
            except ValueError as exc:
                print(f"跳过无法定位的目标 {detection.color}: {exc}", flush=True)
                continue
            previous = selected.get(detection.color)
            if previous is None or detection.confidence > previous[0].confidence:
                selected[detection.color] = (detection, position)
        return {color: position for color, (_, position) in selected.items()}

    def garbage_run(self, image):
        # AtlasDetector warms up once, then performs detection and coordinate scaling.
        return self.get_pos(image)

    def server_joint(self, posxy):
        return self.kinematics.solve(*posxy)

    def grasp_one(self, colors=None, announce=None):
        """Grasp one reachable block.

        Without `colors` the most confident block goes first. With `colors`
        only those colours are grasped, nearest to the arm (smallest y) first,
        ties broken by confidence. Returns the grasped colour, or None when
        nothing could be grasped. `announce(color)` is called before the arm moves.
        """
        candidates = []
        for detection in self.last_detections:
            if colors is not None and detection.color not in colors:
                continue
            try:
                candidates.append((detection, self.coordinates.bbox_to_base(detection.bbox_px)))
            except ValueError as exc:
                print(f"跳过无法定位的目标 {detection.color}: {exc}", flush=True)
        if colors is None:
            candidates.sort(key=lambda item: -item[0].confidence)
        else:
            candidates.sort(key=lambda item: (item[1][1], -item[0].confidence))
        for detection, position in candidates:
            try:
                if announce is not None:
                    announce(detection.color)
                self.garbage_grap({detection.color: position})
            except ValueError as exc:
                print(f"跳过不可达目标 {detection.color}: {exc}", flush=True)
            else:
                return detection.color
        return None

    def garbage_grap(self, msg, xy=None):
        if xy is not None:
            self.sorter.observe_joints = validate_joints([*xy, 0, 0, 90])
        for name, posxy in msg.items():
            self.sorter.sort(name, *posxy)
