"""python -m meshpool_harness.office_runtime serve|status|stop"""
import json
import sys


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "status"
    if cmd == "serve":
        from meshpool_harness.office_runtime import broker
        return broker.serve()
    if cmd == "stop":
        from meshpool_harness.office_runtime import stop_broker
        return 0 if stop_broker() else 1
    if cmd == "status":
        from meshpool_harness.office_runtime import status
        print(json.dumps(status(), indent=2, default=str))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
