# PackProof deployment safeguard

The app's production `Dockerfile` runs `compileall` and the full
`pytest` regression suite before an image is eligible to deploy.
The GitHub Actions workflow `verify.yml` builds that same Dockerfile.

For the **existing Render service** (created outside Blueprint management),
also open its Render dashboard, then **Settings → Auto-Deploy →
After CI Checks Pass**. The `autoDeployTrigger: checksPass` field in
`render.yaml` is effective for Blueprint-managed services but **does not
automatically update** a dashboard-managed service.

If the GitHub check fails, inspect that run and fix the code before
deploying. Historical Render failure notifications cannot be revoked.
The prior live deploy remains available during a failed build.

Production smoke check: open the app, switch to guest mode, import a sample
document, choose a product, and open the combined AI workspace. The build
suite never calls external AI services or uses real customer documents.
