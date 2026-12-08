#!/usr/bin/env python3
"""fake_asr — a stand-in transcriber for demos and tests.

The bridge runs MUSE_REMOTE_TRANSCRIBE_CMD on every saved PTT capture and
uses its stdout as the transcript. Point it at a real speech-to-text tool in
production, e.g.:

    MUSE_REMOTE_TRANSCRIBE_CMD='whisper {file} --model tiny -f txt'

This fake ignores the audio content and always "hears" the same sentence, so
the demo can prove the transcript plumbing end-to-end with no model download:

    MUSE_REMOTE_TRANSCRIBE_CMD='python3 fake_asr.py {file}'
"""

import sys

print("turn on the kitchen lights")
sys.exit(0)
