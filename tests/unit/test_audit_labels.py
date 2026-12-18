

def test_recording_and_resume_events_have_spanish_labels():
    from features.audit.presentation.labels import OPERATIONS, SOURCE_EVENTS, WARNINGS
    for op in ("BackfillStarted", "BackfillDone", "BackfillCancelled", "RecordingFailed", "RecordingDeleted",
               "TransmissionResumed", "TransmissionNotResumed"):
        assert op in OPERATIONS and op in SOURCE_EVENTS
    assert "RecordingFailed" in WARNINGS and "TransmissionResumed" not in WARNINGS
