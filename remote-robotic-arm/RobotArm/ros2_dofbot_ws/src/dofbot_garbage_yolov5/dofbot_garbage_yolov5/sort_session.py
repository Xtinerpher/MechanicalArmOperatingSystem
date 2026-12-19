class ColorSortSession:
    """Bounded retries for a chosen colour set, one block per colour.

    A grasp counts as done when the colour is gone from the next frame.
    The run ends when every colour is done, the attempt budget is spent,
    no wanted colour is seen for `missing_limit` frames, or what is seen
    cannot be grasped.
    """

    def __init__(self, colors, missing_limit=10):
        self.remaining = list(dict.fromkeys(colors))
        self.budget = max(3, 2 * len(self.remaining))
        self.missing_limit = missing_limit
        self.attempts = 0
        self.succeeded = []
        self.notes = {}
        self.visible = False
        self.stop_reason = "未完成"
        self._awaiting = None
        self._missing = 0
        self._stopped = False

    @property
    def finished(self):
        return self._stopped

    def announce(self, color):
        print(f"第 {self.attempts + 1}/{self.budget} 次抓取: {color}", flush=True)

    def record(self, color):
        """The arm moved for `color`; its result is judged on the next frame."""
        self.attempts += 1
        self._awaiting = color

    def see(self, detected_colors):
        if self._awaiting is not None:
            color, self._awaiting = self._awaiting, None
            if color in detected_colors:
                self.notes[color] = "抓取后仍在板上"
                print(f"抓取失败: {color}（抓取后仍在板上）", flush=True)
            else:
                self.remaining.remove(color)
                self.succeeded.append(color)
                self.notes.pop(color, None)
                print(f"抓取成功: {color}", flush=True)
        self.visible = any(color in detected_colors for color in self.remaining)
        self._missing = 0 if self.visible else self._missing + 1
        if not self.remaining:
            self._stop("全部完成")
        elif self.attempts >= self.budget:
            self._stop(f"抓取次数已用完（{self.budget} 次）")
        elif self._missing >= self.missing_limit:
            self._stop(f"连续 {self.missing_limit} 帧未检测到待抓颜色")

    def cannot_grasp(self):
        """Wanted colours are visible but none can be located or solved."""
        self._stop("无法抓取（无法定位或无逆解）")

    def _stop(self, reason):
        self._stopped = True
        self.stop_reason = reason

    def summary(self):
        failed = ", ".join(
            f"{color}（{self.notes.get(color, self.stop_reason)}）" for color in self.remaining
        )
        return (f"结束: {self.stop_reason}；共抓取 {self.attempts} 次\n"
                f"成功: {', '.join(self.succeeded) or '无'}\n"
                f"失败: {failed or '无'}")
