# meshpool_ui (Flutter front end)

Client of the Python backend's local API. See `docs/flutter-migration.md`.

Run against a dev backend:

    bash testkit/dev_app.sh 8790 /tmp/mp-dev-home        # prints the launch URL in /tmp/app-8790.log
    cd flutter_app && MESHPOOL_LAUNCH_URL=URL flutter run -d linux

Checks: `flutter analyze && flutter test`. The live backend test runs when `MESHPOOL_LAUNCH_URL` is set.
