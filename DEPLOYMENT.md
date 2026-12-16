# PackFit deployment

The production `Dockerfile` runs `compileall` and the full `pytest` suite
before an image can deploy; GitHub Actions `verify.yml` builds the same image.

`render.yaml` defines a **new** service, `packfit-cloud`, so the existing
PackProof service keeps running. Create it from the Blueprint, then set
`SUPABASE_ANON_KEY` in the Render dashboard if sign-in is wanted. Without it,
the app runs in guest mode with the scenario dataset.

Signed-in projects are stored as JSON at `<user_id>/packfit/project.json` in the
existing private bucket `packproof-private`, so the per-user Storage policy
already in place applies unchanged.

Smoke check: open the app → 立即體驗 → 新品包裝方案 → confirm the 3D view and
that 方案 C is recommended.
