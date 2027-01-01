# PR 65 validator preflight

The roster checks that ffmpeg and ffprobe exist and execute successfully before reserving a scheduled slot and before each acquisition. A missing, non-starting, timed-out, or failing validator emits a sanitized validator_unavailable event and stops the worker. If the environment changes during a failed acquisition the worker stops rather than classifying the failure as an ordinary candidate rejection. A previously reserved item requires reconciliation before restart.

The offline regression suite verifies missing executables, an executable that cannot start, no slot reservation or discovery on preflight failure, and subsequent successful processing after the environment is repaired. Offline replay replaces the executable checks with a fixture and does not invoke external validators.
