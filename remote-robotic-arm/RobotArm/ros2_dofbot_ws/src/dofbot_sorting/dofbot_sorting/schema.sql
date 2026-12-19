-- Version 2. Initialization is an explicit offline operation, never an HTTP side effect.
CREATE TABLE control_sessions (
    session_id TEXT PRIMARY KEY,
    epoch TEXT NOT NULL,
    active INTEGER NOT NULL CHECK(active IN (0,1)),
    controller INTEGER NOT NULL DEFAULT 0 CHECK(controller IN (0,1)),
    created_at TEXT NOT NULL,
    heartbeat_at TEXT,
    released_at TEXT
);
CREATE UNIQUE INDEX one_controller ON control_sessions(controller) WHERE controller=1 AND active=1;
CREATE TABLE batches (
    batch_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES control_sessions(session_id),
    expected_colors TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('running','stopping','completed','completed_with_skips','stopped','needs_review')),
    phase TEXT CHECK(phase IN ('observing','recognizing','locating','executing')),
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    ended_at TEXT,
    reason TEXT NOT NULL DEFAULT '',
    missing_count INTEGER NOT NULL DEFAULT 0 CHECK(missing_count BETWEEN 0 AND 3),
    machine_reason TEXT NOT NULL DEFAULT '',
    review_note TEXT NOT NULL DEFAULT '',
    has_anomaly INTEGER NOT NULL DEFAULT 0 CHECK(has_anomaly IN (0,1)),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
    CHECK((state IN ('completed','completed_with_skips','stopped'))=(ended_at IS NOT NULL)),
    CHECK(state NOT IN ('completed','completed_with_skips','stopped','needs_review') OR phase IS NULL)
);
CREATE UNIQUE INDEX one_open_batch ON batches((1)) WHERE state IN ('running','stopping','needs_review');
CREATE INDEX batch_time ON batches(started_at DESC,batch_id DESC);
CREATE INDEX batch_state ON batches(state);
CREATE TABLE targets (
    target_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    color TEXT NOT NULL CHECK(color IN ('red','green','blue','yellow')),
    state TEXT NOT NULL CHECK(state IN ('pending','processing','completed','failed','skipped','unknown')),
    reason TEXT NOT NULL DEFAULT '',
    recheck_count INTEGER NOT NULL DEFAULT 0 CHECK(recheck_count IN (0,1)),
    scan_id TEXT,
    command_id TEXT,
    UNIQUE(batch_id,color), UNIQUE(batch_id,target_id),
    FOREIGN KEY(batch_id,scan_id) REFERENCES scans(batch_id,scan_id),
    FOREIGN KEY(batch_id,command_id) REFERENCES motions(batch_id,command_id)
);
CREATE TABLE scans (
    scan_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    requested_at TEXT NOT NULL,
    captured_at TEXT,
    status TEXT CHECK(status IN ('OK','CAPTURE_ERROR','INFERENCE_ERROR','IMAGE_SAVE_ERROR')),
    reason TEXT NOT NULL DEFAULT '',
    model_version TEXT,
    calibration_version TEXT,
    metadata_json TEXT,
    original_json TEXT,
    annotated_json TEXT,
    UNIQUE(batch_id,scan_id)
);
CREATE INDEX scan_batch ON scans(batch_id,requested_at,scan_id);
CREATE TABLE detections (
    scan_id TEXT NOT NULL REFERENCES scans(scan_id),
    detection_id TEXT NOT NULL,
    color TEXT NOT NULL CHECK(color IN ('red','green','blue','yellow')),
    left_px INTEGER NOT NULL, top_px INTEGER NOT NULL,
    right_px INTEGER NOT NULL, bottom_px INTEGER NOT NULL,
    score REAL NOT NULL CHECK(score>=0 AND score<=1),
    CHECK(left_px<right_px AND top_px<bottom_px),
    PRIMARY KEY(scan_id,detection_id)
);
CREATE TABLE motions (
    command_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    target_id TEXT, scan_id TEXT,
    action TEXT NOT NULL CHECK(action IN ('observe','sort')),
    parameters_json TEXT NOT NULL,
    submission TEXT NOT NULL CHECK(submission IN ('prepared','sending','submitted','terminal')),
    state TEXT CHECK(state IN ('accepted','running','completed','failed','unknown')),
    phase TEXT NOT NULL DEFAULT '',
    error_code TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE(batch_id,command_id),
    FOREIGN KEY(batch_id,target_id) REFERENCES targets(batch_id,target_id),
    FOREIGN KEY(batch_id,scan_id) REFERENCES scans(batch_id,scan_id),
    CHECK(action!='sort' OR (target_id IS NOT NULL AND scan_id IS NOT NULL))
);
CREATE INDEX motion_batch ON motions(batch_id);
CREATE UNIQUE INDEX one_live_motion ON motions((1)) WHERE submission!='terminal';
CREATE TABLE events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    scope TEXT NOT NULL CHECK(scope IN ('batch','target')),
    state TEXT NOT NULL,
    target_id TEXT, scan_id TEXT, command_id TEXT,
    garbage_class TEXT, phase TEXT,
    occurred_at TEXT NOT NULL, reason TEXT NOT NULL,
    FOREIGN KEY(batch_id,target_id) REFERENCES targets(batch_id,target_id),
    FOREIGN KEY(batch_id,scan_id) REFERENCES scans(batch_id,scan_id),
    FOREIGN KEY(batch_id,command_id) REFERENCES motions(batch_id,command_id),
    CHECK((scope='target')=(target_id IS NOT NULL)),
    CHECK((scope='target' AND state IN ('pending','processing','completed','failed','skipped','unknown'))
       OR (scope='batch' AND state IN ('running','stopping','completed','completed_with_skips','stopped','needs_review')))
);
CREATE INDEX event_batch ON events(batch_id,seq);
CREATE TABLE control_requests (
    request_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES control_sessions(session_id),
    action TEXT NOT NULL CHECK(action IN ('start','stop','close_review')),
    payload_json TEXT NOT NULL,
    resolution TEXT NOT NULL CHECK(resolution IN ('accepted','rejected')),
    result_json TEXT NOT NULL,
    batch_id TEXT REFERENCES batches(batch_id),
    created_at TEXT NOT NULL
);
-- One entry per sort, never per observe. Motion and detection metadata stay at source.
CREATE TABLE grasp_attempts (
    command_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    attempt_no INTEGER NOT NULL CHECK(attempt_no BETWEEN 1 AND 8),
    before_scan_id TEXT NOT NULL,
    detection_id TEXT,
    after_scan_id TEXT,
    clear_count INTEGER NOT NULL DEFAULT 0 CHECK(clear_count BETWEEN 0 AND 2),
    verification TEXT NOT NULL DEFAULT 'moving' CHECK(verification IN
        ('moving','checking','passed','visible','unknown','failed','cancelled')),
    ended_at TEXT,
    UNIQUE(batch_id,attempt_no), UNIQUE(batch_id,before_scan_id),
    FOREIGN KEY(batch_id,command_id) REFERENCES motions(batch_id,command_id),
    FOREIGN KEY(before_scan_id,detection_id) REFERENCES detections(scan_id,detection_id),
    FOREIGN KEY(batch_id,after_scan_id) REFERENCES scans(batch_id,scan_id)
);
CREATE UNIQUE INDEX one_pending_check ON grasp_attempts(batch_id) WHERE verification IN ('moving','checking');
PRAGMA user_version=2;
