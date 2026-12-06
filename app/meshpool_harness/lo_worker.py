"""Old name of meshpool_harness.office_runtime.lo_worker, kept so existing imports (and tests that patch it) reach the same
module object. New code imports from meshpool_harness.office_runtime."""
import sys

from meshpool_harness.office_runtime import lo_worker as _m

sys.modules[__name__] = _m
